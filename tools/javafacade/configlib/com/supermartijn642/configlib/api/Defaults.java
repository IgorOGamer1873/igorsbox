package com.supermartijn642.configlib.api;

import java.util.function.Supplier;

final class Defaults implements IConfigBuilder {
    public IConfigBuilder push(String c) { return this; }
    public IConfigBuilder pop() { return this; }
    public IConfigBuilder categoryComment(String c) { return this; }
    public IConfigBuilder gameRestart() { return this; }
    public IConfigBuilder dontSync() { return this; }
    public IConfigBuilder onlyOnClient() { return this; }
    public IConfigBuilder onlyOnServer() { return this; }
    public IConfigBuilder comment(String c) { return this; }
    public Supplier<Boolean> define(String n, boolean d) { return () -> d; }
    public Supplier<Integer> define(String n, int d, int a, int b) { return () -> d; }
    public Supplier<Long> define(String n, long d, long a, long b) { return () -> d; }
    public Supplier<Double> define(String n, double d, double a, double b) { return () -> d; }
    public <T extends Enum<T>> Supplier<T> define(String n, T d) { return () -> d; }
    public Supplier<String> define(String n, String d, int a, int b) { return () -> d; }
    public void build() {}
}
