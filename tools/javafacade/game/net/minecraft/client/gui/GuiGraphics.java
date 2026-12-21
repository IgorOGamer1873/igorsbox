/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.client.gui;

import net.minecraft.fusion.Host;

/** Draws with Fusion's HUD. */
public class GuiGraphics {
    public int drawString(String text, int x, int y, int color) {
        Host.drawString(text, x, y, color);
        return x + text.length() * 6;
    }
}
