package frc.robot.io;
public interface SolenoidIO extends AutoCloseable {
    void set(boolean extended);
    boolean get();
    @Override void close();
}