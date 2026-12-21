/* Fusion facade: Minecraft's names, our own code (no Mojang code). */
package net.minecraft.client.gui;

import net.minecraft.network.chat.Component;

/** The game's font: widths as Fusion measures them (the printable ASCII characters each frame; others count 6). */
public class Font {
    public final int lineHeight = 9;
    private static int[] ascii;
    private static String asciiFrom = "";

    /** Called by the bridge with Fusion's "font.ascii" fact: the widths of characters 32 to 126, comma separated. */
    public static void widths(String table) {
        if (table.equals(asciiFrom) || table.isEmpty()) return;
        String[] parts = table.split(",");
        int[] w = new int[95];
        for (int i = 0; i < 95; i++) w[i] = i < parts.length ? parse(parts[i]) : 6;
        ascii = w; asciiFrom = table;
    }
    private static int parse(String s) { try { return Integer.parseInt(s.trim()); } catch (NumberFormatException e) { return 6; } }

    public int width(String text) {
        if (text == null) return 0;
        int w = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if (c == '\u00a7' && i + 1 < text.length()) { i++; continue; }  // formatting codes take no room
            w += ascii != null && c >= 32 && c <= 126 ? ascii[c - 32] : 6;
        }
        return w;
    }
    public int width(Component text) { return text == null ? 0 : width(text.getString()); }
    public String plainSubstrByWidth(String text, int max) {
        int w = 0, i = 0;
        for (; i < text.length(); i++) { w += width(String.valueOf(text.charAt(i))); if (w > max) break; }
        return text.substring(0, i);
    }

}
