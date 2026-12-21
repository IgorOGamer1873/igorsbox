/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.network.chat;

public interface Component {
    static MutableComponent literal(String text) { return MutableComponent.ofLiteral(text); }
    static MutableComponent translatable(String key) { return MutableComponent.ofKey(key, null, new Object[0]); }
    static MutableComponent translatable(String key, Object... args) { return MutableComponent.ofKey(key, null, args); }
    static MutableComponent translatableWithFallback(String key, String fallback) { return MutableComponent.ofKey(key, fallback, new Object[0]); }
    static MutableComponent translatableWithFallback(String key, String fallback, Object... args) { return MutableComponent.ofKey(key, fallback, args); }
    static MutableComponent empty() { return MutableComponent.ofLiteral(""); }

    /** The text with the player's language. */
    String getString();
    MutableComponent copy();
    default MutableComponent plainCopy() { return copy(); }
}
