#ifndef RECOVERY_GATE_H
#define RECOVERY_GATE_H
#include <arpa/inet.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

enum trigger { CACHED, AT_COMPLETION, ON_REPORT, NOMINAL_TIMER, FIXED, COMPUTATION_ONLY };
enum { MS = 1000000 };
struct decision {
    int verdict;  // Positive, denial, or -1 for absent/unmatched.
    int64_t sent, received, evaluated;
};
static struct decision initial = {.verdict = -1}, reply = {.verdict = -1};
static enum trigger policy;
static int job, fault, segments, success_ms, failure_ms, port, delay_ms, value;
static bool model_run, use_send_bound, get_initial, pending, queried, terminal, timer_created;
static int64_t job_start, start_tag, compute_ns, compute_tag, report_ns, report_tag = -1;
static int64_t handler_ns, answer_tag = -1, fresh_ns, deadline_ns, gate_ns, release_ns;
static int64_t gate_tag = -1, release_age = -1, timer_offset, timer_ns, trigger_ns;
static int64_t timer_tag = -1;
static const char *reason, *selected = "none";
static pthread_t worker, timer_thread;
static pthread_mutex_t gate_lock = PTHREAD_MUTEX_INITIALIZER;
static volatile int output_mailbox;

static int64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}
static void pace_until(int64_t due) {
    int64_t remaining;
    while ((remaining = due - now_ns()) > 0) {
        struct timespec ts = {remaining / 1000000000, remaining % 1000000000};
        nanosleep(&ts, NULL);
    }
}
static int setting(const char *name) {
    const char *v = getenv(name);
    if (!v) { fprintf(stderr, "missing %s\n", name); exit(2); }
    return atoi(v);
}
static void configure(void) {
    job = setting("JOB"); fault = setting("FAULT"); segments = setting("SEGMENTS");
    success_ms = setting("SUCCESS_MS"); failure_ms = setting("FAILURE_MS");
    fresh_ns = (int64_t)setting("FRESH_MS") * MS;
    deadline_ns = (int64_t)setting("DEADLINE_MS") * MS;
    policy = setting("POLICY"); model_run = setting("MODEL_RUN");
    port = setting("PORT"); delay_ms = setting("DELAY_MS");
    use_send_bound = setting("SEND_BOUND");
    get_initial = getenv("SST_INITIAL") && atoi(getenv("SST_INITIAL"));
    if (policy == NOMINAL_TIMER || policy == FIXED)
        timer_offset = (int64_t)setting("TIMER_MS") * MS;
}

// One trusted local adapter, one fixed subject/operation/resource, one socket per
// request. The job identifier and request ordinal bind the adapter's response
// to this call; neither field asserts an SST policy version.
static struct decision exchange(int ordinal, int injected_ms) {
    struct decision d = {.verdict = -1, .sent = now_ns()};
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(port)};
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    struct timeval timeout = {.tv_sec = 1};
    if (fd < 0) return d;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
    if (connect(fd, (struct sockaddr *)&address, sizeof(address)) == 0) {
        FILE *stream = fdopen(fd, "r+");
        if (stream) {
            int id, verdict, returned_ordinal;
            int64_t evaluation;
            char line[128];
            if (fprintf(stream, "%d %d %d\n", job, injected_ms, ordinal) > 0 &&
                fflush(stream) == 0 && fgets(line, sizeof(line), stream)) {
                d.received = now_ns();
                if (sscanf(line, "%d %d %" SCNd64 " %d", &id, &verdict,
                           &evaluation, &returned_ordinal) == 4 && id == job &&
                    returned_ordinal == ordinal && (verdict == 0 || verdict == 1) &&
                    (use_send_bound || (evaluation >= d.sent && evaluation <= d.received))) {
                    d.verdict = verdict;
                    d.evaluated = use_send_bound ? 0 : evaluation;
                }
            }
            fclose(stream);
            return d;
        }
    }
    close(fd);
    return d;
}
static int64_t basis(struct decision d) {
    return use_send_bound ? d.sent : d.evaluated;
}
static bool valid_at(struct decision d, int64_t t) {
    return d.verdict == 1 && t - basis(d) <= fresh_ns;
}
static void *request_decision(void *action) {
    struct decision d = exchange(1, delay_ms);
    pthread_mutex_lock(&gate_lock);
    reply = d;
    pthread_mutex_unlock(&gate_lock);
    lf_schedule(action, 0);
    return NULL;
}
// Call with gate_lock held. Publish the observation before starting the worker.
static void launch(void *action) {
    if (queried || terminal || initial.verdict == 0) return;
    queried = true;
    trigger_ns = now_ns();
    pending = pthread_create(&worker, NULL, request_decision, action) == 0;
    if (!pending) { perror("pthread_create(request)"); exit(1); }
}
static void *observe_timer(void *action) {
    pace_until(job_start + timer_offset);
    pthread_mutex_lock(&gate_lock);
    timer_ns = now_ns();
    if (!terminal && (policy == FIXED || !compute_ns)) launch(action);
    pthread_mutex_unlock(&gate_lock);
    return NULL;
}
static void begin_job(void *action) {
    if (get_initial) initial = exchange(0, 0);
    job_start = now_ns();
    if (!use_send_bound)
        initial = (struct decision){.verdict=1, .received=job_start, .evaluated=job_start};
    if (!model_run && (policy == NOMINAL_TIMER || policy == FIXED)) {
        if (pthread_create(&timer_thread, NULL, observe_timer, action)) {
            fprintf(stderr, "could not start observation timer\n"); exit(1);
        }
        timer_created = true;
    }
}
// All physical local observations serialize under gate_lock. A completed
// response is visible once the worker publishes it. The LF answer action wakes
// a controller otherwise waiting for a decision. An optional worker is drained
// even when the original decision releases the output before its callback.
static void finish_gate(int64_t tag) {
    if (!compute_ns || terminal) return;
    int64_t at = now_ns();
    const char *candidate = "none";
    int64_t evidence = 0;
    if (model_run) reason = "lf-complete";
    else if (policy == COMPUTATION_ONLY) reason = "computed";
    else if (initial.verdict == 0 || reply.verdict == 0) reason = "denied";
    else {
        if (valid_at(reply, at)) { candidate = "response"; evidence = basis(reply); }
        else if (valid_at(initial, at)) { candidate = "initial"; evidence = basis(initial); }
        if (evidence) {
            // Check the final time sample after selecting the actual evidence.
            at = now_ns();
            if (at - evidence <= fresh_ns && at - job_start <= deadline_ns) {
                output_mailbox = value;
                release_ns = at;
                reason = "dispatch";
            } else if (at - evidence <= fresh_ns) reason = "deadline";
            else if (pending) return;
            else reason = "stale";
        } else if (pending) return;
        else if (reply.verdict == 1 || initial.verdict == 1) reason = "stale";
        else reason = "error";
    }
    gate_ns = at; gate_tag = tag; selected = candidate;
    release_age = evidence ? at - evidence : -1;
    terminal = true;
}
// Diagnostic availability, ignoring D. Worker receipt can precede the handler.
// At a known denial's receipt even the initial positive is unusable.
static int64_t available_at(struct decision d) {
    if (d.verdict != 1 || initial.verdict == 0) return 0;
    int64_t t = compute_ns > d.received ? compute_ns : d.received;
    if (reply.verdict == 0 && reply.received <= t) return 0;
    return valid_at(d, t) ? t : 0;
}
static long long rel(int64_t t) { return t ? (long long)(t - job_start) : -1; }
static void print_trace(void) {
    if (timer_created) pthread_join(timer_thread, NULL);
    int64_t first = available_at(initial), second = available_at(reply);
    int64_t ready = !first || (second && second < first) ? second : first;
    if (model_run || policy == COMPUTATION_ONLY) ready = 0;
    printf("TRACE {\"report_tag_ns\":%lld,\"compute_tag_ns\":%lld,\"answer_tag_ns\":%lld,"
           "\"gate_tag_ns\":%lld,\"timer_tag_ns\":%lld,\"report_ns\":%lld,\"compute_ns\":%lld,"
           "\"timer_due_ns\":%lld,\"timer_ns\":%lld,\"trigger_ns\":%lld,\"send_ns\":%lld,"
           "\"evaluation_ns\":%lld,\"receive_ns\":%lld,\"handler_ns\":%lld,\"ready_ns\":%lld,"
           "\"gate_ns\":%lld,\"dispatch_ns\":%lld,\"age_ns\":%lld,\"requests\":%d,"
           "\"initial_requests\":%d,\"initial_send_ns\":%lld,\"initial_receive_ns\":%lld,"
           "\"initial_verdict\":%d,\"reply_verdict\":%d,\"selected\":\"%s\",\"reason\":\"%s\",\"value\":%d}\n",
           (long long)report_tag,(long long)compute_tag,(long long)answer_tag,(long long)gate_tag,
           (long long)timer_tag,rel(report_ns),rel(compute_ns),
           (long long)((policy == NOMINAL_TIMER || policy == FIXED) ? timer_offset : -1),
           rel(timer_ns),rel(trigger_ns),rel(reply.sent),rel(reply.evaluated),rel(reply.received),
           rel(handler_ns),rel(ready),rel(gate_ns),rel(release_ns),(long long)release_age,queried,
           get_initial,rel(initial.sent),rel(initial.received),initial.verdict,reply.verdict,
           selected,reason,value);
}
#endif
