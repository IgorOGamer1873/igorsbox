/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.fusion;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;

/** Fusion's events, one at a time: a HUD frame, a tooltip. */
public final class Bridge {
    /** What answers a tooltip event (the Fabric API facade puts itself here). */
    public interface Tooltips { void add(ItemStack stack, TooltipFlag flag, List<Component> lines); }
    public static Tooltips tooltips;

    public static void loop(Minecraft mc, GuiGraphics g) {
        for (int e; (e = Host.nextEvent()) != Host.STOP; Host.eventDone()) {
            try {
                if (e == Host.FRAME) mc.gui.render(g, 0.5f);
                else if (e == Host.TOOLTIP) tooltip();
            } catch (RuntimeException ex) {
                System.err.println("[fusion] " + ex);
            }
        }
    }

    private static void tooltip() {
        if (tooltips == null) return;
        String id = Host.eventText();
        int damage = Host.eventInt(0), max = Host.eventInt(1), flags = Host.eventInt(2), count = Host.eventInt(3);
        ItemStack stack = new ItemStack(Item.byId(id), count, damage, max);
        TooltipFlag flag = new TooltipFlag.Default((flags & 1) != 0, (flags & 2) != 0);
        List<Component> lines = new ArrayList<>();
        tooltips.add(stack, flag, lines);
        for (Component line : lines) {
            MutableComponent.visitAny(line, Host::tooltipPiece, -1);
            Host.tooltipLineEnd();
        }
    }

    /** On the Java machine: load every facade class so Mixin applies (and exports) each mixin. */
    public static void loadAll() {
        try (java.io.InputStream in = Bridge.class.getResourceAsStream("/fusion-classes.txt")) {
            if (in == null) return;
            for (String name : new String(in.readAllBytes(), java.nio.charset.StandardCharsets.UTF_8).split("\n")) {
                if (name.isBlank()) continue;
                try { Class.forName(name.trim(), false, Bridge.class.getClassLoader()); }
                catch (Throwable t) { System.out.println("[fusion] could not load " + name + ": " + t); }
            }
        } catch (java.io.IOException e) {
            System.out.println("[fusion] " + e);
        }
    }

    private Bridge() {}
}
