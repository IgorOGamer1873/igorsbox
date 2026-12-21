/* Fusion facade: Minecraft's names, our own code (no Mojang code). */
package net.minecraft.client.gui;

import net.minecraft.client.Minecraft;
import net.minecraft.fusion.Host;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;

/** What the HUD draws with in 26.4 (vanilla's GuiGraphicsExtractor): each call becomes one of Fusion's draws.
 *  Colours are ARGB, as vanilla takes them. Not here yet: the pose stack, scissors, entities, maps, tooltips. */
public class GuiGraphicsExtractor {
    private final Minecraft minecraft;
    int width, height;

    public GuiGraphicsExtractor(Minecraft minecraft) { this.minecraft = minecraft; }

    /** Called by the bridge before each frame with the GUI's size in GUI pixels. */
    public void fusionSize(int width, int height) { this.width = width; this.height = height; }

    public int guiWidth() { return width; }
    public int guiHeight() { return height; }
    public float partialTicks() { return 1.0f; }
    public int mouseX() { return -1; }
    public int mouseY() { return -1; }

    public void fill(int x0, int y0, int x1, int y1, int color) { Host.fill(x0, y0, x1, y1, color); }
    public void fill(GuiPipeline pipeline, int x0, int y0, int x1, int y1, int color) { fill(x0, y0, x1, y1, color); }
    /** Drawn with the top colour (Fusion's gradient is not reached yet). */
    public void fillGradient(int x0, int y0, int x1, int y1, int top, int bottom) { fill(x0, y0, x1, y1, top); }
    public void horizontalLine(int x0, int x1, int y, int color) { fill(Math.min(x0, x1), y, Math.max(x0, x1) + 1, y + 1, color); }
    public void verticalLine(int x, int y0, int y1, int color) { fill(x, Math.min(y0, y1) + 1, x + 1, Math.max(y0, y1), color); }
    public void outline(int x, int y, int w, int h, int color) {
        fill(x, y, x + w, y + 1, color); fill(x, y + h - 1, x + w, y + h, color);
        fill(x, y + 1, x + 1, y + h - 1, color); fill(x + w - 1, y + 1, x + w, y + h - 1, color);
    }

    public void text(Font font, String text, int x, int y, int color) { text(font, text, x, y, color, true); }
    public void text(Font font, String text, int x, int y, int color, boolean shadow) { if (text != null) Host.drawText(text, x, y, color, shadow); }
    public void text(Font font, Component text, int x, int y, int color) { text(font, text, x, y, color, true); }
    public void text(Font font, Component text, int x, int y, int color, boolean shadow) { if (text != null) text(font, text.getString(), x, y, color, shadow); }
    public void centeredText(Font font, String text, int x, int y, int color) { text(font, text, x - font.width(text) / 2, y, color); }
    public void centeredText(Font font, Component text, int x, int y, int color) { centeredText(font, text.getString(), x, y, color); }
    public void textWithBackdrop(Font font, Component text, int x, int y, int width, int color) {
        fill(x - 2, y - 2, x + width + 2, y + 9 + 2, 0x80000000);
        text(font, text, x, y, color);
    }

    // a whole sprite, as its gui.scaling says (Fusion's blitSprite)
    public void blitSprite(GuiPipeline p, Identifier sprite, int x, int y, int w, int h) { blitSprite(p, sprite, x, y, w, h, -1); }
    public void blitSprite(GuiPipeline p, Identifier sprite, int x, int y, int w, int h, float alpha) {
        blitSprite(p, sprite, x, y, w, h, (Math.round(Math.max(0f, Math.min(1f, alpha)) * 255) << 24) | 0xFFFFFF);
    }
    public void blitSprite(GuiPipeline p, Identifier sprite, int x, int y, int w, int h, int color) { Host.drawSprite(sprite.toString(), x, y, w, h, -1, -1, -1, -1, color); }
    // part of a sprite: (u, v) in the sprite's own pixels, a sprite that is spriteWidth x spriteHeight
    public void blitSprite(GuiPipeline p, Identifier sprite, int spriteWidth, int spriteHeight, int u, int v, int x, int y, int w, int h) {
        blitSprite(p, sprite, spriteWidth, spriteHeight, u, v, x, y, w, h, -1);
    }
    public void blitSprite(GuiPipeline p, Identifier sprite, int spriteWidth, int spriteHeight, int u, int v, int x, int y, int w, int h, int color) {
        Host.drawSprite(sprite.toString(), x, y, w, h, u, v, w, h, color);
    }

    public void item(ItemStack stack, int x, int y) { item(stack, x, y, 0); }
    public void item(ItemStack stack, int x, int y, int seed) { if (stack != null && !stack.isEmpty()) Host.drawItem(stack.getItem().toString(), x, y, 16); }
    public void fakeItem(ItemStack stack, int x, int y) { item(stack, x, y); }
    public void fakeItem(ItemStack stack, int x, int y, int seed) { item(stack, x, y); }
}
