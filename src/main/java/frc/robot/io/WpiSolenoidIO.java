package frc.robot.io;
import edu.wpi.first.wpilibj.PneumaticsModuleType;
import edu.wpi.first.wpilibj.Solenoid;
public final class WpiSolenoidIO implements SolenoidIO {
    private final Solenoid solenoid;
    public WpiSolenoidIO(PneumaticsModuleType module, int channel) {
        solenoid = new Solenoid(module, channel);
    }
    @Override public void set(boolean extended) { solenoid.set(extended); }
    @Override public boolean get() { return solenoid.get(); }
    @Override public void close() { solenoid.close(); }
}