/* Fusion facade: Minecraft's names, our own code (no Mojang code). */
package net.minecraft.fusion;

/** The calls into Fusion, through the channel of this run: the translated module's imports, or a socket to Fusion
 *  when a real Java machine runs the mods (Fusion's "in real time" mode). With neither there are no events. */
public final class Host {
    static final boolean TRANSLATED = System.getProperty("java.vm.name", "").isEmpty() || System.getProperty("java.vm.name", "").contains("TeaVM");
    public static final int STOP = 0, FRAME = 1, TOOLTIP = 2;

    public interface Channel {
        int nextEvent();
        void eventDone();
        String eventText();
        int eventInt(int index);
        void drawString(String text, int x, int y, int color);
        void tooltipPiece(String text, int color);
        void tooltipLineEnd();
        /** One fact about the game Fusion gave for this frame ("gui.width", "crosshair.entity"...), "" when none. */
        String query(String key);
        void drawText(String text, int x, int y, int color, boolean shadow);
        /** Sprite `name` over (x, y, w, h); (u, v, uw, vh) its part in the sprite's own pixels, uw < 0 = the whole sprite. */
        void drawSprite(String name, int x, int y, int w, int h, float u, float v, float uw, float vh, int color);
        void fill(int x0, int y0, int x1, int y1, int color);
        void drawItem(String id, int x, int y, int size);
    }

    public static Channel channel = TRANSLATED ? new WasmChannel() : new NoChannel();

    public static int nextEvent() { return channel.nextEvent(); }
    public static void eventDone() { channel.eventDone(); }
    public static String eventText() { return channel.eventText(); }
    public static int eventInt(int index) { return channel.eventInt(index); }
    public static void drawString(String text, int x, int y, int color) { channel.drawString(text, x, y, color); }
    public static void tooltipPiece(String text, int color) { channel.tooltipPiece(text, color); }
    public static void tooltipLineEnd() { channel.tooltipLineEnd(); }
    public static String query(String key) { return channel.query(key); }
    public static int queryInt(String key, int otherwise) {
        try { return Integer.parseInt(channel.query(key)); } catch (NumberFormatException e) { return otherwise; }
    }
    public static void drawText(String text, int x, int y, int color, boolean shadow) { channel.drawText(text, x, y, color, shadow); }
    public static void drawSprite(String name, int x, int y, int w, int h, float u, float v, float uw, float vh, int color) { channel.drawSprite(name, x, y, w, h, u, v, uw, vh, color); }
    public static void fill(int x0, int y0, int x1, int y1, int color) { channel.fill(x0, y0, x1, y1, color); }
    public static void drawItem(String id, int x, int y, int size) { channel.drawItem(id, x, y, size); }

    static final class NoChannel implements Channel {
        public int nextEvent() { return STOP; }
        public void eventDone() {}
        public String eventText() { return ""; }
        public int eventInt(int index) { return 0; }
        public void drawString(String text, int x, int y, int color) { System.out.println("[draw] \"" + text + "\" at " + x + "," + y); }
        public void tooltipPiece(String text, int color) {}
        public void tooltipLineEnd() {}
        public String query(String key) { return ""; }
        public void drawText(String text, int x, int y, int color, boolean shadow) { System.out.println("[draw] \"" + text + "\" at " + x + "," + y); }
        public void drawSprite(String name, int x, int y, int w, int h, float u, float v, float uw, float vh, int color) { System.out.println("[draw] sprite " + name + " at " + x + "," + y); }
        public void fill(int x0, int y0, int x1, int y1, int color) {}
        public void drawItem(String id, int x, int y, int size) {}
    }

    private Host() {}
}
