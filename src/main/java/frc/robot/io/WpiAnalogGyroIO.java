package frc.robot.io;
import edu.wpi.first.wpilibj.AnalogGyro;
public final class WpiAnalogGyroIO implements GyroIO, AutoCloseable {
    private final AnalogGyro gyro;
    public WpiAnalogGyroIO(int channel) { gyro = new AnalogGyro(channel); }
    @Override public double getAngleDegrees() { return gyro.getAngle(); }
    @Override public double getRateDegreesPerSecond() { return gyro.getRate(); }
    @Override public void reset() { gyro.reset(); }
    @Override public void close() { gyro.close(); }
}