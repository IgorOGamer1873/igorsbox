/* Fusion facade: Minecraft's names, our own code (no Mojang code). */
package net.minecraft.client.gui;

import net.minecraft.client.Minecraft;
import net.minecraft.world.entity.player.Player;

/** The HUD of 26.4 (vanilla's Hud), as Fusion runs it: Fusion draws the game's own HUD in Rust, so each part here is
 *  empty and called in vanilla's order every frame. A mod's mixin that ADDS drawing at a part's start or end draws on
 *  Fusion's HUD; one that changes or cancels the game's own drawing changes nothing (that drawing is Fusion's). */
public class Hud {
    private final Minecraft minecraft;

    public Hud(Minecraft minecraft) { this.minecraft = minecraft; }

    public void extractRenderState(GuiGraphicsExtractor graphics) {
        extractCameraOverlays(graphics);
        extractCrosshair(graphics);
        extractHotbarAndDecorations(graphics);
        extractEffects(graphics);
        extractBossOverlay(graphics);
        extractSleepOverlay(graphics);
        extractDemoOverlay(graphics);
        extractScoreboardSidebar(graphics);
        extractOverlayMessage(graphics);
        extractTitle(graphics);
        extractChat(graphics);
        extractSubtitleOverlay(graphics, false);
    }

    private void extractBossOverlay(GuiGraphicsExtractor graphics) {}
    public void extractDebugOverlay(GuiGraphicsExtractor graphics) {}
    private void extractSubtitleOverlay(GuiGraphicsExtractor graphics, boolean deferred) {}
    public void extractDeferredSubtitles() {}
    private void extractCameraOverlays(GuiGraphicsExtractor graphics) {}
    private void extractSleepOverlay(GuiGraphicsExtractor graphics) {}
    private void extractOverlayMessage(GuiGraphicsExtractor graphics) {}
    private void extractTitle(GuiGraphicsExtractor graphics) {}
    private void extractChat(GuiGraphicsExtractor graphics) {}
    private void extractScoreboardSidebar(GuiGraphicsExtractor graphics) {}
    private void extractCrosshair(GuiGraphicsExtractor graphics) {}
    private void extractEffects(GuiGraphicsExtractor graphics) {}
    private void extractHotbarAndDecorations(GuiGraphicsExtractor graphics) {
        extractItemHotbar(graphics);
        extractSelectedItemName(graphics);
    }
    private void extractItemHotbar(GuiGraphicsExtractor graphics) {}
    private void extractSelectedItemName(GuiGraphicsExtractor graphics) {}
    private void extractDemoOverlay(GuiGraphicsExtractor graphics) {}
    private Player getCameraPlayer() { return minecraft.player; }
}
