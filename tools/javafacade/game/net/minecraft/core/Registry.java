/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.core;

import net.minecraft.resources.Identifier;

public interface Registry<T> {
    Identifier getKey(T value);
    T getValue(Identifier id);
}
