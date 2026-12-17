import java.nio.file.Path;
import org.lflang.cli.CliBase;
import org.lflang.cli.Lfd;
import org.lflang.cli.Io;
import org.lflang.diagram.synthesis.LinguaFrancaSynthesis;
import de.cau.cs.kieler.klighd.LightDiagramServices;
import de.cau.cs.kieler.klighd.setup.KlighdStandaloneSetup;
import de.cau.cs.kieler.klighd.util.KlighdSynthesisProperties;

public class Overview {
    public static void main(String[] sources) {
        var lfd = CliBase.getInjector("lfd", Io.SYSTEM).getInstance(Lfd.class);
        KlighdStandaloneSetup.initialize();
        var options = new KlighdSynthesisProperties()
            .configureSynthesisOptionValue(LinguaFrancaSynthesis.SHOW_PORT_NAMES, false)
            .configureSynthesisOptionValue(LinguaFrancaSynthesis.SPACING, 30);
        for (String source : sources) {
            var path = Path.of(source).toAbsolutePath();
            var model = lfd.getResource(path).getContents().get(0);
            var filename = path.getFileName().toString().replace(".lf", ".svg");
            var result = LightDiagramServices.renderOffScreen(model, "svg", filename, options);
            if (!result.isOK()) throw new IllegalStateException(result.toString());
        }
    }
}

