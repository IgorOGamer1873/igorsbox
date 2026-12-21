/* Fusion facade: Minecraft's names, our own code (no Mojang code). */

package net.minecraft.client;

import java.io.File;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.fusion.Bridge;
import net.minecraft.world.entity.Entity;

/** The game object: keeps the game folder (Fabric starts the mods right after it is made) and answers Fusion's events.
 *  `player` and `crosshairPickEntity` are set by the bridge from what Fusion says before each HUD frame. */
public class Minecraft {
    private static Minecraft instance;
    public final File gameDirectory;
    public final Gui gui;
    public final Font font = new Font();
    public LocalPlayer player;
    public Entity crosshairPickEntity;

    public Minecraft(File gameDirectory) {
        this.gameDirectory = gameDirectory;
        instance = this;
        this.gui = new Gui(this);
    }

    public static Minecraft getInstance() { return instance; }

    /** Only on a real Java machine (the translated module starts at Start): with -Dfusion.socket it answers Fusion's
     *  events (the "in real time" mode); without, it only loads every class so the mixins are applied and exported. */
    public void run() {
        String socket = System.getProperty("fusion.socket");
        if (socket == null) { Bridge.loadAll(); return; }
        int lines = net.minecraft.fusion.JvmLang.load(System.getProperty("fusion.lang", "en_us"));
        System.out.println("[fusion] real-time mode: " + lines + " language lines");
        net.minecraft.fusion.Host.channel = new net.minecraft.fusion.SocketChannel(socket);
        Bridge.loop(this, new GuiGraphics());
    }
}
