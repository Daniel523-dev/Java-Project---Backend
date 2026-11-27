package frc.robot.io;
import edu.wpi.first.wpilibj.DigitalInput;
public final class WpiDigitalSensorIO implements DigitalSensorIO, AutoCloseable {
    private final DigitalInput input;
    public WpiDigitalSensorIO(int channel) { input = new DigitalInput(channel); }
    @Override public boolean get() { return input.get(); }
    @Override public void close() { input.close(); }
}