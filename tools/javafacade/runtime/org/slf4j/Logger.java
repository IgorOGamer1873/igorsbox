package org.slf4j;
/* Fusion: the slf4j names a mod logs with; the lines go to Fusion's log. */
public interface Logger {
    void info(String msg); void info(String msg, Object... args);
    void warn(String msg); void warn(String msg, Object... args);
    void error(String msg); void error(String msg, Object... args); void error(String msg, Throwable t);
    void debug(String msg); void debug(String msg, Object... args);
    default boolean isDebugEnabled() { return false; }
}
