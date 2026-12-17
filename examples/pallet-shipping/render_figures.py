"""Generate native LF diagrams and timing diagrams from the runner's event CSVs."""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

FIGURES = (
    ("re-execution", "PalletPickupReExecution", 42,
     (("finish-last", "Check when the pickup command is ready"), ("report-last", "Check when the controller reports a failure"))),
    ("timer", "PalletPickupTimer", 42,
     (("timer-last13", "Check at 30 ms if unfinished"), ("fixed-last13", "Check at 6 ms on every job"))),
    ("revocation", "PalletPickupRevocation", 32,
     (("revoked-cached", "Use the initial decision"), ("revoked-recheck", "Require a new decision at completion"))),
)


def timing(traces):
    data = json.loads((traces / "manifest.json").read_text())
    if "scan_ms" not in data:
        return FIGURES, "ms", 1e6
    deadline = data["deadline_ms"] / 1000
    figures = (
        (*FIGURES[0][:2], deadline, FIGURES[0][3]),
        (*FIGURES[1][:2], deadline,
         (("timer-overrun", "Check at 6.5 s if unfinished"), ("fixed-last", "Check at 5 s on every task"))),
        (*FIGURES[2][:2], deadline, FIGURES[2][3]),
    )
    return figures, "s", 1e9


def native_diagram(entry, temp, out, stem, compact=False):
    lfd = shutil.which(os.environ.get("LFD", "lfd"))
    inkscape = shutil.which("inkscape") or "/Applications/Inkscape.app/Contents/MacOS/inkscape"
    if not lfd or not Path(inkscape).is_file():
        raise RuntimeError("Figure regeneration needs lfd on PATH (or set LFD) and Inkscape.")
    lib = Path(lfd).resolve().parents[1] / "lib"
    if compact:
        # Render the same LF source with port labels hidden for the paper.
        overview = entry.parents[1] / "Overview.java"
        subprocess.run(["java", "-cp", str(lib / "*"), str(overview), str(entry)], cwd=temp, check=True)
    else:
        subprocess.run([lfd, str(entry)], cwd=temp, check=True)
    svg = out/(stem+"-lf.svg")
    # Preserve the native drawing while omitting the exporter timestamp and trailing blanks.
    drawing = (temp/(entry.stem+".svg")).read_text(encoding="utf-8")
    drawing = re.sub(r"(<desc>[^<]*?)\s+Date:[^<]*(</desc>)", r"\1\2", drawing)
    svg.write_text("\n".join(line.rstrip() for line in drawing.splitlines())+"\n", encoding="utf-8")
    # lfd lays out labels with the Overpass typeface bundled in its CLI.
    # Expose the same font to Inkscape without installing it on the host.
    env = os.environ.copy()
    jars = sorted((Path(lfd).resolve().parents[1]/"lib").glob("de.cau.cs.kieler.klighd.setup-*.jar"))
    if jars:
        if sys.platform == "darwin":
            # Inkscape on macOS searches ~/Library/Fonts, ignoring XDG_DATA_HOME.
            env["HOME"] = str(temp)
            fonts = temp/"Library"/"Fonts"
        else:
            env["XDG_DATA_HOME"] = str(temp/"xdg")
            fonts = temp/"xdg"/"fonts"
        fonts.mkdir(parents=True, exist_ok=True)
        with ZipFile(jars[0]) as jar:
            (fonts/"overpass-regular.otf").write_bytes(jar.read("fonts/overpass-regular.otf"))
    subprocess.run([inkscape, str(svg), "--export-type=pdf", "--export-filename="+str(out/(stem+"-lf.pdf"))],
                   check=True, env=env)


def sequence(traces, panels, deadline, target):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MultipleLocator
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "pdf.fonttype": 42})
    blue, green, red, dark = "#185590", "#12624a", "#8a3040", "#202833"
    fig, axes = plt.subplots(2, 1, figsize=(7.6, 3.6), sharex=True)
    fig.subplots_adjust(left=.205, right=.98, top=.955, bottom=.155, hspace=.42)
    _, unit, divisor = timing(traces)
    upper = 8 if unit == "s" else (36 if deadline == 32 else 50)
    for ax, (name, title) in zip(axes, panels):
        with (traces/(name+".csv")).open() as f:
            rows = list(csv.DictReader(f))
        events = {r["event"]: (int(r["time_ns"])/divisor, float(r["value"])) for r in rows}
        ax.set_xlim((-.1, upper+.6) if unit == "s" else (-1.0, upper+1))
        ax.set_ylim(-.48, 2.68)
        ax.set_title(title, loc="left", fontsize=10.2, fontweight="bold", color=dark, pad=3)
        ax.set_yticks([2,1,0], ["Pickup controller", "Authorization service", "Pickup command"])
        ax.tick_params(axis="y", length=0, pad=6, labelsize=9)
        ax.tick_params(axis="x", length=2.5, color="#77818a", labelsize=8)
        for spine in ax.spines.values():
            spine.set_visible(False)
        for y in (0,1,2):
            ax.hlines(y, 0, upper, color="#c8cdd2", linewidth=.75, zorder=0)
        ax.axvline(deadline, color="#404853", linestyle=(0,(2,2)), linewidth=1.0, zorder=0)
        def point(x, y, shape, color, size=23):
            ax.scatter(x, y, marker=shape, s=size, color=color, zorder=4, clip_on=False)
        def label(x, y, msg, offset=(2,4), ha="left", color=dark):
            ax.annotate(msg, (x,y), xytext=offset, textcoords="offset points", ha=ha,
                        va="bottom", fontsize=8.5, color=color, annotation_clip=False,
                        bbox=dict(facecolor="white", linewidth=0, pad=.15))
        def arrow(x, first, last, color):
            ax.annotate("", xy=(x,last), xytext=(x,first),
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=1.25,
                                        mutation_scale=9, shrinkA=0, shrinkB=0))
        t0, _ = events["initial_grant"]
        point(t0, 1, "o", blue)
        label(t0, 1, "grant 0", offset=(3,3), color=blue)
        if "failure" in events:
            t, _ = events["failure"]
            point(t, 2, "X", red)
            label(t, 2, f"failure {t:g}", (-4,3), "right", red)
        if "revocation_ack" in events:
            t, _ = events["revocation_ack"]
            point(t, 1, "X", red)
            label(t, 1, f"hold acknowledged {t:g}", (-4,3), "right", red)
        command, _ = events["command"]
        point(command, 2, "s", dark, 18)
        right = unit == "ms" and deadline-command <= 2
        label(command, 2, f"ready {command:g}", (-3,4) if right else (2,4),
              "right" if right else ("left" if unit == "s" else "center"))
        if "request" in events:
            q, _ = events["request"]
            a, granted = events["reply"]
            color = blue if granted else red
            arrow(q, 1.92, 1.05, blue)
            arrow(a, 1.08, 1.93, color)
            ax.hlines(1, q, a, color=blue, linewidth=1.7)
            label(q, 1, f"request {q:g}", (-3,-10), "right", blue)
            label(a, 1, ("grant" if granted else "deny")+f" {a:g}", (3,-10), color=color)
        outcome = next(r for r in rows if r["event"] in {"late","denied","write"})
        at = int(outcome["time_ns"])/divisor
        released = outcome["event"] == "write"
        after_hold = released and "revocation_ack" in events
        direction = green if released and not after_hold else red
        point(at, 0, "o" if released else "X", direction, 27)
        msg = {"write":"issued", "late":"late reply", "denied":"withheld"}[outcome["event"]]
        msg = "issued after hold" if after_hold else msg
        label(at, 0, f"{msg} {at:g}", (-5,1), "right", direction)
        ax.xaxis.set_major_locator(MultipleLocator(1 if unit == "s" else 5))
    axes[-1].set_xlabel(f"LF logical time since task start ({unit})       Dashed line at the {deadline:g} {unit} deadline", fontsize=9.0, labelpad=4)
    fig.savefig(target, format="pdf", facecolor="white", metadata={"Title":target.stem})
    plt.close(fig)


def combined(native, seq, target):
    from pypdf import PdfReader, PdfWriter, Transformation
    pages = [PdfReader(p).pages[0] for p in (native,seq)]
    width, margin = 560.0, 8.0
    scales = [(width-2*margin)/float(p.mediabox.width) for p in pages]
    heights = [k*float(p.mediabox.height) for k,p in zip(scales,pages)]
    height = sum(heights)+2*margin+10.0
    writer = PdfWriter()
    writer.pdf_header = "%PDF-1.5"
    sheet = writer.add_blank_page(width=width, height=height)
    top = height-margin
    for page,k,h in zip(pages,scales,heights):
        sheet.merge_transformed_page(page, Transformation().scale(k).translate(margin,top-h))
        top -= h+10.0
    writer.write(target)
    writer.close()


def live_revocation(traces, target):
    """One trace per control, plotted against task start and command publication."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    manifest = json.loads((traces/"manifest.json").read_text())
    if manifest.get("mode") != "live" or not manifest.get("complete"):
        raise RuntimeError("The comparison of elapsed physical times requires a completed live SST run.")
    ordered = [("permitted-cached","Permitted, cached"), ("permitted-recheck","Permitted, fresh check"),
               ("revoked-cached","Held, cached"), ("revoked-recheck","Held, fresh check")]
    cases = []
    for name, label in ordered:
        with (traces/(name+".csv")).open() as stream:
            events = {r["event"]:int(r["time_ns"])/1e6 for r in csv.DictReader(stream)}
        terminal = next(k for k in ("write","denied","late","stale","unavailable") if k in events)
        cases.append((label, events, terminal))
    green, red, blue, gray = "#12624a", "#8a3040", "#185590", "#3c4652"
    fig, (left,right) = plt.subplots(1, 2, figsize=(7.6, 2.55),
                                     gridspec_kw={"width_ratios":[1,1.2]})
    fig.subplots_adjust(left=.23, right=.98, top=.82, bottom=.24, wspace=.15)
    system = {"Darwin": "macOS"}.get(manifest["os"], manifest["os"])
    warehouse = "scan_ms" in manifest
    description = (f"{manifest['deadline_ms']/1000:g} s command deadline" if warehouse else f"{manifest['time_scale']} ms per scenario unit")
    fig.suptitle(f"Live SST on {system} ({manifest['machine']})     •     {description}", x=.24, ha="left",
                 fontsize=10.6, fontweight="bold")
    left.set_title("Time since task start (s)" if warehouse else "Time since task start (ms)", loc="left", fontsize=9)
    right.set_title("Time since command was ready (ms)", loc="left", fontsize=9)
    for ax in (left,right):
        ax.set_ylim(-.48, 3.55)
        ax.grid(axis="x", color="#d9dce0", linewidth=.55)
        ax.set_axisbelow(True)
        ax.tick_params(axis="both", length=0, labelsize=8)
        for spine in ax.spines.values():
            spine.set_visible(False)
    left.set_yticks(range(3,-1,-1), [c[0] for c in cases])
    right.set_yticks([])
    end = max(e["command"] for _, e, _ in cases)
    tail = max(max(e[k],e.get("reply",0)) - e["command"] for _,e,k in cases)
    left.set_xlim(-.04*end, 1.12*end)
    if warehouse:
        from matplotlib.ticker import FuncFormatter
        left.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x/1000:g}"))
    right.set_xlim(-.04*max(1, tail), (2.1 if warehouse else 1.7)*max(1, tail))
    for i, (label, e, k) in enumerate(cases):
        y = 3-i
        ready = e["command"]
        left.hlines(y, 0, ready, color="#a8afb6", linewidth=.9)
        left.plot(ready,y,marker="s",ms=5,color=gray)
        if "revocation_ack" in e:
            left.plot(e["revocation_ack"],y,marker="X",ms=6,color=red)
            left.annotate(f"{e['revocation_ack']/1000:.3f}" if warehouse else f"{e['revocation_ack']:.1f}", (e["revocation_ack"],y),
                          xytext=(0,5), textcoords="offset points", ha="center", fontsize=8, color=red)
        if "request" in e:
            q, a = e["request"]-ready, e["reply"]-ready
            right.plot([q,a],[y,y],color=blue,lw=2.3,solid_capstyle="butt")
            right.plot(q,y,marker="|",ms=8,color=blue)
        delay = e[k]-ready
        after_hold = k == "write" and "revocation_ack" in e
        color = green if k=="write" and not after_hold else red
        right.plot(delay,y,marker="o" if k=="write" else "X",ms=5.5,color=color)
        word = {"write":"issued","denied":"denied","late":"late","stale":"stale","unavailable":"error"}[k]
        word = "issued after hold" if after_hold else word
        right.annotate(f"{word} +{delay:.2f}", (delay,y),xytext=(5,0),textcoords="offset points",
                       ha="left",va="center",fontsize=8.5,color=color)
    fig.text(.23,.07,"×  hold acknowledged      ■  command ready      blue line = additional check",
             fontsize=8, color=gray)
    fig.savefig(target, format="pdf", facecolor="white", metadata={"Title":"Live SST revocation controls"})
    plt.close(fig)


def motivation(traces, target):
    """Show the two companies and the cached pickup that violates a shipment hold."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Polygon, Rectangle

    with (traces/"revoked-cached.csv").open() as stream:
        events = {r["event"]: r for r in csv.DictReader(stream)}
    figures, unit, divisor = timing(traces)
    grant, hold, issue = (int(events[key]["time_ns"]) / divisor
                          for key in ("initial_grant", "revocation_ack", "write"))
    deadline = next(d for name, _, d, _ in figures if name == "revocation")
    if not grant < hold < issue <= deadline:
        raise ValueError("Expected an on-time command after an acknowledged hold.")
    pallet, dock = (events[e]["value"] for e in ("pallet_ready", "arrived_at_dock"))
    ink, blue, pale, red = "#162f42", "#216380", "#dcecf2", "#962e30"
    gold, carton = "#d29238", "#f8e2b8"
    fig = plt.figure(figsize=(3.5, 120/72))
    ax = fig.add_axes((0, 0, 1, 1), xlim=(0, 252), ylim=(0, 120))
    ax.axis("off")

    def label(x, y, value, size=8, color=ink, bold=False):
        ax.text(x, y, value, ha="center", va="center", fontsize=size, color=color,
                weight="bold" if bold else "normal", linespacing=1.08)

    def box(x, y, w, h, fill, edge=ink):
        ax.add_patch(Rectangle((x, y), w, h, facecolor=fill, edgecolor=edge, lw=.85))

    def line(x, y, color=ink, width=1):
        ax.plot(x, y, lw=width, color=color, solid_capstyle="round", solid_joinstyle="round", zorder=1)

    label(45, 114, "(a) Manufacturer", 8.8, bold=True)
    label(205, 114, "(b) Contractor", 8.8, bold=True)
    # Palletizing arm and twelve cartons on the completed pallet.
    box(5, 66, 23, 4, blue)
    box(10, 70, 13, 6, pale)
    for width, color in ((7, ink), (5, blue)):
        line([17, 9, 38, 52], [77, 98, 104, 94], color, width)
    for x, y in ((17, 77), (9, 98), (38, 104), (52, 94)):
        ax.add_patch(Circle((x, y), 3.4, ec=ink, fc=pale, lw=1.2))
    line([52, 52], [91, 89], width=2)
    line([43, 61], [89, 89], width=1.6)
    for i in range(4):
        for j in range(3):
            box(35+i*8.5, 70+j*5.7, 8.5, 5.7, carton)
    box(32, 67.6, 40, 2.4, gold)
    for x in (33, 50, 67):
        box(x, 66, 4, 1.6, ink)
    label(39, 58, "Palletizing robot")
    label(118, 92, f"Pallet {pallet} ready", 8, blue)
    ax.annotate("", (158, 83), (78, 83), arrowprops=dict(arrowstyle="-|>", color=blue, lw=1.3))

    # Driverless forklift facing the load, with the assigned dock behind it.
    line([159, 177, 177], [69, 69, 102], width=2.1)
    box(179, 72, 3, 27, blue)
    ax.add_patch(Polygon([(183, 83), (186, 98), (199, 98), (204, 83)], fc=pale, ec=ink, lw=1.3))
    line([185, 201], [99, 99], width=2)
    box(190, 101, 6, 2.5, blue)
    box(181, 74, 31, 10, gold)
    box(203, 84, 9, 4, gold)
    for x in (186, 206):
        ax.add_patch(Circle((x, 72), 5.6, fc=ink))
        ax.add_patch(Circle((x, 72), 2.4, fc="white"))
    box(219, 66, 30, 36, pale)
    box(223, 66, 22, 23, "white")
    for y in (72, 78, 84):
        line([223, 245], [y, y], blue, .7)
    label(234, 95, f"Dock {dock}", 7.3)
    label(202, 58, "Autonomous forklift")

    # The time axis is proportional. Marker shapes also distinguish the events in print.
    def at(t):
        return 21 + 206*t/deadline
    line([at(grant), at(hold)], [26, 26], blue, 1.7)
    line([at(hold), at(deadline)], [26, 26], red, 1.7)
    label((at(hold)+at(deadline))/2 if unit == "s" else 124, 33, "Shipment on hold", 7.1, red)
    for t, text, symbol, color in (
        (grant, "Initial\ngrant", "o", blue), (hold, "Hold\nacknowledged", "X", red),
        (issue, "Command\nissued", "D", red), (deadline, "Command\ndeadline", "|", ink)):
        ax.plot(at(t), 26, symbol, ms=8 if symbol == "|" else 5.2, color=color, markeredgewidth=1.25)
        x = at(t)
        if unit == "s":
            # Keep the markers proportional and separate their captions.
            caption = {hold: 135, issue: 187, deadline: 231}.get(t, x)
            if caption != x:
                line([x, caption], [22, 20], color, .65)
        else:
            caption = x
        label(x, 44 if unit == "s" else 41, f"{t:g} {unit}", 8, color, True)
        label(caption, 11, text, 7.2 if unit == "s" else 7.6)
    fig.savefig(target, format="pdf", facecolor="white",
                metadata={"Title": "An on-time pickup command after a shipment hold"})
    plt.close(fig)


def company_sequence(trace, target):
    """Draw the exchange between the two companies using an actual LF trace."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    with trace.open() as stream:
        events = {r["event"]: r for r in csv.DictReader(stream)}
    _, unit, divisor = timing(trace.parent)
    pallet = int(events["pallet_ready"]["value"])
    order = int(events["delivery_confirmed"]["value"])
    dock = int(events["arrived_at_dock"]["value"])
    fig, ax = plt.subplots(figsize=(3.5, 2.9))
    fig.subplots_adjust(left=.02, right=.99, bottom=.03, top=.97)
    # Give the time column enough room for the full unit label.
    if unit == "s":
        xs = [.30, .595, .875]
        time_label, label_x, time_x = "seconds (s)", .073, .11
    else:
        xs = [.215, .565, .86]
        time_label, label_x, time_x = unit, .035, .09
    ax.set_xlim(0,1)
    ax.set_ylim(-.12,10)
    ax.axis("off")
    blue, orange, dark = "#205779","#874322","#172a34"
    labels = [("Manufacturer", "Palletizing robot", orange),
              ("Contractor", "Controller & forklift", blue),
              ("Manufacturer", "Auth", orange)]
    ax.text(label_x, 9.85, time_label, ha="center", va="top", fontsize=7.2, color=dark)
    for x, (company, role, color) in zip(xs, labels):
        ax.text(x,9.85,company,ha="center",va="top",fontsize=8,fontweight="bold",color=color)
        ax.text(x,9.23,role,ha="center",va="top",fontsize=7.5,color=dark)
        ax.plot([x,x],[.27,8.64],color="#a7b2b8",lw=.9,ls=(0,(3,2)),zorder=0)

    def timestamp(y, event):
        ax.text(time_x, y, f"{int(events[event]['time_ns'])/divisor:g}", ha="right", va="center", fontsize=8, color=dark)

    def message(y,source,dest,event,label):
        timestamp(y, event)
        left,right=xs[source],xs[dest]
        ax.annotate("",xy=(right,y),xytext=(left,y),arrowprops=dict(arrowstyle="-|>",color=blue if source==1 else orange,lw=1.4,shrinkA=0,shrinkB=0))
        ax.text((left+right)/2,y+.08,label,fontsize=7.5,ha="center",va="bottom",color=dark,
                bbox=dict(facecolor="white", edgecolor="none", pad=.4))

    def activity(y,event,label):
        timestamp(y, event)
        x=xs[1]
        ax.plot(x,y,"o",color=blue,ms=4)
        ax.annotate(label,(x,y),xytext=(6,0),textcoords="offset points",fontsize=7.5,va="center",color=dark,
                    bbox=dict(boxstyle="square,pad=.08",facecolor="white",edgecolor="none"))

    if unit == "s":
        message(8.08,0,1,"pallet_ready",f"Pallet {pallet} ready")
        activity(7.26,"scan_complete","Scan complete")
        activity(6.44,"failure",f"Re-execute segment {events['failure']['value']}")
        message(5.56,1,2,"request","Check permission")
        message(4.72,2,1,"reply","Grant")
        activity(3.94,"write","Issue pickup command")
        activity(3.12,"pickup_started","Start simulated pickup")
        activity(2.30,"lift_complete","Lift complete")
        activity(1.48,"arrived_at_dock",f"Arrive at dock {dock}")
        message(.60,1,0,"delivery_confirmed",f"Order {order} delivered")
    else:
        message(8.04,0,1,"pallet_ready",f"Pallet {pallet} ready")
        activity(7.12, "failure", f"Re-execute segment {events['failure']['value']}")
        message(6.01,1,2,"request","Check permission")
        message(4.90,2,1,"reply","Grant")
        activity(3.86,"write","Issue pickup command")
        activity(2.89,"pickup_started","Start simulated pickup")
        activity(1.92,"arrived_at_dock",f"Arrive at dock {dock}")
        message(.7,1,0,"delivery_confirmed",f"Order {order} delivered")
    fig.savefig(target,format="pdf",facecolor="white",metadata={"Title":"Pallet pickup and delivery to the shipping dock"})
    plt.close(fig)


def policy_comparison(traces, target):
    """Show the same six LF simulations in three compact panels."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figures, unit, divisor = timing(traces)
    seconds = unit == "s"
    limits = (4.8, 8) if seconds else (0, 48)
    panels = (
        ("(a) Re-execution", ("At completion", "On failure report")),
        ("(b) Timer", ("If unfinished at 6.5 s", "Fixed at 5 s") if seconds else
         ("If unfinished at 30 ms", "Fixed at 6 ms")),
        ("(c) Shipment hold", ("Cached grant", "Required fresh check")),
    )
    blue, red, green, dark = "#185590", "#8a3040", "#12624a", "#202833"
    fig, axes = plt.subplots(3, 1, figsize=(7.1, 3.05), sharex=True)
    fig.subplots_adjust(left=.19, right=.77, top=.87, bottom=.16, hspace=.61)
    fig.text(.19, .98, "◆  Command ready     ×  Failure or hold acknowledged     ━  Authorization exchange",
             fontsize=8, va="top", color=dark)
    for ax, (_, _, deadline, cases), (title, labels) in zip(axes, figures, panels):
        ax.set_title(title, loc="left", fontsize=9, fontweight="bold", color=dark, pad=2)
        ax.set_title(f"{deadline:g} {unit} deadline", loc="right", fontsize=7.5, pad=2)
        ax.set(xlim=limits, ylim=(-.47, 1.48), yticks=[1, 0], yticklabels=labels)
        ax.axvline(deadline, color=dark, linestyle=(0, (2, 2)), linewidth=.8, zorder=0)
        ax.tick_params(axis="both", length=0, labelsize=8)
        for spine in ax.spines.values():
            spine.set_visible(False)
        for y, (case, _) in zip((1, 0), cases):
            with (traces / (case + ".csv")).open() as stream:
                events = {row["event"]: int(row["time_ns"]) / divisor for row in csv.DictReader(stream)}
            ax.hlines(y, *limits, color="#c8cdd2", linewidth=.7, zorder=0)
            ax.plot(events["command"], y+.12, "D", ms=3.7, color=dark)
            signal = events.get("failure", events.get("revocation_ack"))
            if signal is not None:
                ax.plot(signal, y+.12, "x", ms=4.5, color=red)
            if "request" in events:
                start, end = events["request"], events["reply"]
                ax.hlines(y-.14, start, end, color=blue, linewidth=2.2)
                ax.plot([start, end], [y-.14, y-.14], "|", ms=5, color=blue)
            terminal, = {"write", "late", "denied"}.intersection(events)
            after_hold = terminal == "write" and "revocation_ack" in events
            at = events[terminal]
            if terminal == "late":
                # The initial grant is outdated when the command becomes available.
                result = f"Outdated initial grant\nLate reply at {events['reply']:g} {unit}"
            elif terminal == "denied":
                result = f"Denied at {at:g} {unit}"
            elif after_hold:
                result = f"Issued after hold at {at:g} {unit}"
            else:
                result = f"Issued at {at:g} {unit}"
            color = green if terminal == "write" and not after_hold else red
            ax.plot(at, y, "o", ms=4, color=color)
            ax.text(1.02, y, result, transform=ax.get_yaxis_transform(), va="center", fontsize=8, color=color, linespacing=1.05)
    axes[-1].set_xticks([i/2 for i in range(10, 17)] if seconds else range(0, 46, 5))
    axes[-1].set_xlabel(f"LF logical time since task start ({unit})", fontsize=8.5, labelpad=3)
    fig.savefig(target, format="pdf", facecolor="white", metadata={"Title": "Pallet pickup policy comparisons"})
    plt.close(fig)


def make_figures(root, programs, traces, out, live=None):
    import matplotlib
    from pypdf import PdfWriter
    matplotlib.rcParams["pdf.fonttype"] = 42
    manifest = json.loads((traces/"manifest.json").read_text())
    if not manifest["complete"] or manifest["mode"] != "model" or manifest["time_scale"] != 1:
        raise RuntimeError("Select a completed LF simulation run with a time scale of 1.")
    source_records = [manifest]
    if live is not None:
        source_records.append(json.loads((live/"manifest.json").read_text()))
    expected = {str(entry) for entry in programs.values()}
    for record in source_records:
        actual = record["source_sha256"]
        if not expected.issubset(actual):
            raise RuntimeError("This trace was recorded with different LF entry points.")
        for rel, fingerprint in actual.items():
            if Path(rel).suffix in (".lf", ".h") and hashlib.sha256((root/rel).read_bytes()).hexdigest() != fingerprint:
                raise RuntimeError("LF sources changed since these traces. Regenerate this run before plotting.")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lf-diagrams-") as tmp:
        preview = PdfWriter()
        focus = out/"shipping-motivation.pdf"
        motivation(traces, focus)
        preview.append(focus)
        exchange = out/"shipping-companies.pdf"
        company_sequence(traces/"report-last.csv",exchange)
        preview.append(exchange)
        overview = out/"shipping-policy-comparison.pdf"
        policy_comparison(traces, overview)
        preview.append(overview)
        figures, unit, _ = timing(traces)
        if unit == "s":
            native_diagram(root/programs["PalletPickupTimer"], Path(tmp), out, "shipping-overview", compact=True)
        for name, program, deadline, panels in figures:
            stem = "shipping-"+name
            native_diagram(root/programs[program], Path(tmp), out, stem)
            seq = out/(stem+"-sequence.pdf")
            sequence(traces, panels, deadline, seq)
            both = out/(stem+".pdf")
            combined(out/(stem+"-lf.pdf"), seq, both)
            preview.append(both)
        if live is not None:
            physical = out/"shipping-revocation-live.pdf"
            live_revocation(live, physical)
            preview.append(physical)
        preview.write(out/"LF_SST_Example_Figures.pdf")
        preview.close()
    print(f"Generated native LF diagrams and execution sequences in {out}")
