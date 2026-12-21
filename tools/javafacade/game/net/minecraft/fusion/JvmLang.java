/* Fusion facade: Minecraft's names, our own code (no Mojang code). */
package net.minecraft.fusion;

import java.io.InputStream;
import java.net.JarURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Enumeration;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;

/** On a real Java machine: the mods' language lines, read from their own jars (English, then the player's language). */
public final class JvmLang {
    public static int load(String lang) {
        int n = 0;
        try {
            Enumeration<URL> mods = JvmLang.class.getClassLoader().getResources("fabric.mod.json");
            while (mods.hasMoreElements()) {
                URL u = mods.nextElement();
                if (!(u.openConnection() instanceof JarURLConnection c)) continue;
                JarFile jar = c.getJarFile();
                for (String want : new String[] {"en_us", lang}) {
                    for (Enumeration<JarEntry> e = jar.entries(); e.hasMoreElements(); ) {
                        JarEntry entry = e.nextElement();
                        if (!entry.getName().matches("assets/[^/]+/lang/" + want + "\\.json")) continue;
                        try (InputStream in = jar.getInputStream(entry)) {
                            n += parse(new String(in.readAllBytes(), StandardCharsets.UTF_8));
                        }
                    }
                }
            }
        } catch (Exception e) {
            System.out.println("[fusion] language lines: " + e);
        }
        return n;
    }

    /** A flat JSON object of strings, as language files are. */
    static int parse(String s) {
        int n = 0, i = 0;
        while (true) {
            String[] k = new String[1];
            i = string(s, i, k); if (i < 0) return n;
            i = s.indexOf(':', i); if (i < 0) return n;
            String[] v = new String[1];
            int j = skip(s, i + 1);
            if (j >= s.length() || s.charAt(j) != '"') { i = j; continue; }
            i = string(s, j, v); if (i < 0) return n;
            Lang.put(k[0], v[0]); n++;
        }
    }

    private static int skip(String s, int i) { while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++; return i; }

    private static int string(String s, int i, String[] out) {
        i = s.indexOf('"', i); if (i < 0) return -1;
        StringBuilder b = new StringBuilder();
        for (i++; i < s.length(); i++) {
            char c = s.charAt(i);
            if (c == '"') { out[0] = b.toString(); return i + 1; }
            if (c != '\\' || i + 1 >= s.length()) { b.append(c); continue; }
            char e = s.charAt(++i);
            switch (e) {
                case 'n' -> b.append('\n'); case 't' -> b.append('\t'); case 'r' -> b.append('\r'); case 'b' -> b.append('\b'); case 'f' -> b.append('\f');
                case 'u' -> { b.append((char) Integer.parseInt(s.substring(i + 1, i + 5), 16)); i += 4; }
                default -> b.append(e);
            }
        }
        return -1;
    }

    private JvmLang() {}
}
