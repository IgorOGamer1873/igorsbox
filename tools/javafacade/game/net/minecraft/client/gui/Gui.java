/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.client.gui;

import net.minecraft.client.Minecraft;

/** The game's GUI: since 26.4 its HUD is `hud`. `render` is kept for the facade's own older test mods. */
public class Gui {
    public final Hud hud;

    public Gui(Minecraft minecraft) { this.hud = new Hud(minecraft); }

    public void render(GuiGraphics graphics, float partialTick) {
    }
}
