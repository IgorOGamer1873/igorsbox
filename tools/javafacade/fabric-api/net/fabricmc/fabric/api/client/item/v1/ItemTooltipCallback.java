/* Fusion facade of the Fabric API: Fabric's names, our own code. */
package net.fabricmc.fabric.api.client.item.v1;

import java.util.List;
import net.fabricmc.fabric.api.event.Event;
import net.minecraft.fusion.Bridge;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;

@FunctionalInterface
public interface ItemTooltipCallback {
    Event<ItemTooltipCallback> EVENT = Hook.make();

    void getTooltip(ItemStack stack, Item.TooltipContext context, TooltipFlag type, List<Component> lines);

    final class Hook {
        static Event<ItemTooltipCallback> make() {
            Event<ItemTooltipCallback> e = new Event<>();
            Bridge.tooltips = (stack, flag, lines) -> {
                for (ItemTooltipCallback l : e.fusionListeners()) l.getTooltip(stack, Item.TooltipContext.EMPTY, flag, lines);
            };
            return e;
        }
        private Hook() {}
    }
}
