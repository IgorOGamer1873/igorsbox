package org.slf4j;

public final class LoggerFactory {
    public static Logger getLogger(String name) { return new Out(name); }
    public static Logger getLogger(Class<?> c) { return new Out(c.getSimpleName()); }
    private LoggerFactory() {}

    private record Out(String name) implements Logger {
        private void say(String level, String msg, Object... args) {
            StringBuilder b = new StringBuilder(msg == null ? "null" : msg);
            for (Object a : args) { int i = b.indexOf("{}"); if (i < 0) break; b.replace(i, i + 2, String.valueOf(a)); }
            System.out.println("[" + name + "/" + level + "] " + b);
        }
        public void info(String m) { say("INFO", m); } public void info(String m, Object... a) { say("INFO", m, a); }
        public void warn(String m) { say("WARN", m); } public void warn(String m, Object... a) { say("WARN", m, a); }
        public void error(String m) { say("ERROR", m); } public void error(String m, Object... a) { say("ERROR", m, a); }
        public void error(String m, Throwable t) { say("ERROR", m + ": " + t); }
        public void debug(String m) {} public void debug(String m, Object... a) {}
    }
}
