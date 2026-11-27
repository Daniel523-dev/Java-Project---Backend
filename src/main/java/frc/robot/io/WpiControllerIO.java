package frc.robot.io;
import edu.wpi.first.wpilibj.DriverStation;
import edu.wpi.first.wpilibj.GenericHID;
public final class WpiControllerIO implements ControllerIO {
    private final GenericHID hid;
    private final int port;
    public WpiControllerIO(GenericHID hid, int port) {
        if (hid == null) throw new NullPointerException("hid");
        this.hid = hid;
        this.port = port;
    }
    @Override public double getAxis(int axis) { return hid.getRawAxis(axis); }
    @Override public boolean getButton(int button) { return hid.getRawButton(button); }
    @Override public boolean isConnected() { return DriverStation.isJoystickConnected(port); }
}