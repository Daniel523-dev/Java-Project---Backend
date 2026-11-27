package frc.robot.io;
import edu.wpi.first.wpilibj.RobotController;
public final class WpiPowerIO implements PowerIO {
    @Override public double getBatteryVoltage() { return RobotController.getBatteryVoltage(); }
    @Override public double getInputCurrentAmps() { return RobotController.getInputCurrent(); }
}