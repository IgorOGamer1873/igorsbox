/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.fusion;

/** UTF-8 by hand (smaller than the charset classes). */
final class Utf8 {
    static byte[] encode(String s) {
        java.io.ByteArrayOutputStream o = new java.io.ByteArrayOutputStream(s.length() + 8);
        for (int i = 0; i < s.length(); i++) {
            int c = s.codePointAt(i);
            if (c > 0xFFFF) i++;
            if (c < 0x80) o.write(c);
            else if (c < 0x800) { o.write(0xC0 | c >> 6); o.write(0x80 | c & 0x3F); }
            else if (c < 0x10000) { o.write(0xE0 | c >> 12); o.write(0x80 | c >> 6 & 0x3F); o.write(0x80 | c & 0x3F); }
            else { o.write(0xF0 | c >> 18); o.write(0x80 | c >> 12 & 0x3F); o.write(0x80 | c >> 6 & 0x3F); o.write(0x80 | c & 0x3F); }
        }
        return o.toByteArray();
    }
    static String decode(byte[] b, int n) {
        StringBuilder s = new StringBuilder(n);
        for (int i = 0; i < n; ) {
            int c = b[i] & 0xFF, extra = c < 0x80 ? 0 : c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : 1;
            int cp = extra == 0 ? c : c & (0x3F >> extra);
            for (int k = 1; k <= extra && i + k < n; k++) cp = cp << 6 | b[i + k] & 0x3F;
            s.appendCodePoint(cp); i += extra + 1;
        }
        return s.toString();
    }
    private Utf8() {}
}
