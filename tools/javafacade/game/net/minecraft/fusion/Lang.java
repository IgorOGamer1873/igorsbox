/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.fusion;

import java.util.HashMap;
import java.util.Map;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;

/** The mods' own language lines (put in when the mod is translated), and Minecraft's rule for %s, %1$s, %d... */
public final class Lang {
    private static final Map<String, String> LINES = new HashMap<>();

    public static void put(String key, String value) { LINES.put(key, value); }
    public static String get(String key) { return LINES.get(key); }

    public static void format(String format, Object[] args, int color, MutableComponent.Piece out) {
        int next = 0, i = 0, n = format.length();
        StringBuilder text = new StringBuilder();
        while (i < n) {
            char c = format.charAt(i);
            if (c != '%' || i + 1 >= n) { text.append(c); i++; continue; }
            int j = i + 1, index = -1;
            while (j < n && Character.isDigit(format.charAt(j))) j++;
            if (j > i + 1 && j < n && format.charAt(j) == '$') { index = Integer.parseInt(format.substring(i + 1, j)) - 1; j++; }
            else j = i + 1;
            if (j >= n || !Character.isLetter(format.charAt(j)) && format.charAt(j) != '%') { text.append(c); i++; continue; }
            char kind = format.charAt(j);
            if (kind == '%') { text.append('%'); i = j + 1; continue; }
            int at = index >= 0 ? index : next++;
            if (text.length() > 0) { out.text(text.toString(), color); text.setLength(0); }
            if (at >= 0 && at < args.length) {
                Object a = args[at];
                if (a instanceof Component comp) MutableComponent.visitAny(comp, out, color);
                else out.text(String.valueOf(a), color);
            }
            i = j + 1;
        }
        if (text.length() > 0) out.text(text.toString(), color);
    }

    private Lang() {}
}
