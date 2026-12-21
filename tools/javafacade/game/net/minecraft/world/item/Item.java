/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.world.item;

import net.minecraft.resources.Identifier;

public class Item {
    private static final java.util.Map<String, Item> ITEMS = new java.util.HashMap<>();
    public final Identifier fusionId;

    private Item(Identifier id) { this.fusionId = id; }

    /** The item of this id (made on first use: Fusion knows the real list). */
    public static Item byId(String id) { return ITEMS.computeIfAbsent(id, k -> new Item(Identifier.parse(k))); }

    @Override public String toString() { return fusionId.toString(); }

    public interface TooltipContext {
        TooltipContext EMPTY = new TooltipContext() {};
    }
}
