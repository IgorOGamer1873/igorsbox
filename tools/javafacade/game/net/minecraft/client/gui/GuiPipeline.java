/* Fusion facade: Minecraft's names, our own code (no Mojang code). */
package net.minecraft.client.gui;

/** How a GUI draw is blended. Fusion draws every sprite the same way, so these only name the vanilla ones. */
public final class GuiPipeline {
    public static final GuiPipeline DEFAULT = new GuiPipeline("default"), INVERT = new GuiPipeline("invert"),
        TEXT_HIGHLIGHT = new GuiPipeline("text_highlight"), TEXTURED = new GuiPipeline("textured"),
        TEXTURED_PREMULTIPLIED_ALPHA = new GuiPipeline("textured_premultiplied_alpha"),
        OPAQUE_TEXTURED_BACKGROUND = new GuiPipeline("opaque_textured_background"), NAUSEA_OVERLAY = new GuiPipeline("nausea_overlay"),
        VIGNETTE = new GuiPipeline("vignette"), CROSSHAIR = new GuiPipeline("crosshair"), MOJANG_LOGO = new GuiPipeline("mojang_logo"),
        TEXT = new GuiPipeline("text"), TEXT_GRAYSCALE = new GuiPipeline("text_grayscale"), END_PORTAL = new GuiPipeline("end_portal");
    private final String name;
    private GuiPipeline(String name) { this.name = name; }
    public int getSortKey() { return name.hashCode(); }
    @Override public String toString() { return name; }
}
