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
    }

    public static Channel channel = TRANSLATED ? new WasmChannel() : new NoChannel();

    public static int nextEvent() { return channel.nextEvent(); }
    public static void eventDone() { channel.eventDone(); }
    public static String eventText() { return channel.eventText(); }
    public static int eventInt(int index) { return channel.eventInt(index); }
    public static void drawString(String text, int x, int y, int color) { channel.drawString(text, x, y, color); }
    public static void tooltipPiece(String text, int color) { channel.tooltipPiece(text, color); }
    public static void tooltipLineEnd() { channel.tooltipLineEnd(); }

    static final class NoChannel implements Channel {
        public int nextEvent() { return STOP; }
        public void eventDone() {}
        public String eventText() { return ""; }
        public int eventInt(int index) { return 0; }
        public void drawString(String text, int x, int y, int color) { System.out.println("[draw] \"" + text + "\" at " + x + "," + y); }
        public void tooltipPiece(String text, int color) {}
        public void tooltipLineEnd() {}
    }

    private Host() {}
}
