/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.network.chat;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.fusion.Lang;

public class MutableComponent implements Component {
    private final String literal, key, fallback;
    private final Object[] args;
    private int color = -1;
    private final List<Component> siblings = new ArrayList<>();

    private MutableComponent(String literal, String key, String fallback, Object[] args) {
        this.literal = literal; this.key = key; this.fallback = fallback; this.args = args;
    }
    static MutableComponent ofLiteral(String text) { return new MutableComponent(text == null ? "null" : text, null, null, null); }
    static MutableComponent ofKey(String key, String fallback, Object[] args) { return new MutableComponent(null, key, fallback, args == null ? new Object[0] : args); }

    public MutableComponent append(Component c) { siblings.add(c); return this; }
    public MutableComponent append(String text) { return append(Component.literal(text)); }
    public List<Component> getSiblings() { return siblings; }

    public MutableComponent withStyle(ChatFormatting f) { if (f.isColor()) color = f.getColor(); else if (f == ChatFormatting.RESET) color = -1; return this; }
    public MutableComponent withStyle(ChatFormatting... fs) { for (ChatFormatting f : fs) withStyle(f); return this; }
    public MutableComponent withColor(int rgb) { color = rgb & 0xFFFFFF; return this; }

    @Override public MutableComponent copy() {
        MutableComponent c = new MutableComponent(literal, key, fallback, args); c.color = color; c.siblings.addAll(siblings); return c;
    }
    @Override public String getString() { StringBuilder b = new StringBuilder(); visit((t, col) -> b.append(t), -1); return b.toString(); }
    @Override public String toString() { return getString(); }

    /** Calls `out` with each piece of text and its colour (-1: the line's own), as the game shows it. */
    public void visit(Piece out, int parentColor) {
        int col = color >= 0 ? color : parentColor;
        if (literal != null) {
            out.text(literal, col);
        } else {
            String format = Lang.get(key);
            if (format == null) format = fallback != null ? fallback : key;
            Lang.format(format, args, col, out);
        }
        for (Component s : siblings) visitAny(s, out, col);
    }

    public static void visitAny(Component c, Piece out, int parentColor) {
        if (c instanceof MutableComponent m) m.visit(out, parentColor);
        else out.text(c.getString(), parentColor);
    }

    public interface Piece { void text(String text, int color); }
}
