/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.core.registries;

import net.minecraft.core.DefaultedRegistry;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.Item;

public final class BuiltInRegistries {
    public static final DefaultedRegistry<Item> ITEM = new DefaultedRegistry<>() {
        @Override public Identifier getKey(Item item) { return item.fusionId; }
        @Override public Item getValue(Identifier id) { return Item.byId(id.toString()); }
    };
    private BuiltInRegistries() {}
}
