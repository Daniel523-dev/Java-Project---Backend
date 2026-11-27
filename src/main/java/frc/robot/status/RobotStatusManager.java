package frc.robot.status;
import java.util.LinkedHashMap;
import java.util.Map;
import edu.wpi.first.wpilibj.DriverStation;
import edu.wpi.first.wpilibj.RobotController;
import edu.wpi.first.wpilibj.smartdashboard.SmartDashboard;
import frc.robot.io.OperatorInput;
import frc.robot.subsystem.ClimberSubsystem;
import frc.robot.subsystem.ShooterSubsystem;
public final class RobotStatusManager {
    private final ShooterSubsystem shooter;
    private final ClimberSubsystem climber;
    private final OperatorInput input;
    public RobotStatusManager(ShooterSubsystem shooter, ClimberSubsystem climber, OperatorInput input) {
        this.shooter=shooter; this.climber=climber; this.input=input;
    }
    public Map<String,Object> snapshot() {
        Map<String,Object> v=new LinkedHashMap<>();
        String mode=DriverStation.isTest()?"Test":DriverStation.isAutonomous()?"Autonomous":DriverStation.isTeleop()?"Teleop":"Disabled";
        double forward=-input.getLeftY(), right=input.getLeftX();
        v.put("robot.enabled",DriverStation.isEnabled()); v.put("robot.mode",mode);
        v.put("robot.batteryVoltage",RobotController.getBatteryVoltage()); v.put("robot.inputCurrent",RobotController.getInputCurrent());
        v.put("controller.connected",DriverStation.isJoystickConnected(0)); v.put("controller.emulated",input.isEmulated());
        v.put("controller.leftX",input.getLeftX()); v.put("controller.leftY",input.getLeftY());
        v.put("controller.rightX",input.getRightX()); v.put("controller.rightY",input.getRightY());
        v.put("controller.forward",forward); v.put("controller.right",right);
        v.put("controller.leftTrigger",input.getLeftTriggerAxis()); v.put("controller.rightTrigger",input.getRightTriggerAxis());
        v.put("controller.dpad",input.getPOV());
        v.put("controller.a",input.getAButton()); v.put("controller.b",input.getBButton());
        v.put("controller.x",input.getXButton()); v.put("controller.y",input.getYButton());
        v.put("controller.lb",input.getLeftBumper()); v.put("controller.rb",input.getRightBumper());
        v.put("controller.back",input.getBackButton()); v.put("controller.start",input.getStartButton());
        v.put("controller.ls",input.getLeftStickButton()); v.put("controller.rs",input.getRightStickButton());
        v.put("controller.arrow.up",forward>0.25); v.put("controller.arrow.down",forward< -0.25);
        v.put("controller.arrow.left",right< -0.25); v.put("controller.arrow.right",right>0.25);
        v.put("shooter.targetRPM",shooter.getTargetRPM()); v.put("shooter.measuredRPM",shooter.getMeasuredRPM());
        v.put("shooter.running",shooter.isRunning()); v.put("shooter.ready",shooter.isReady());
        v.put("shooter.report",shooter.getFeature().getReport());
        v.put("climber.extension",climber.getExtension()); v.put("climber.direction",climber.getDirection().name());
        v.put("climber.report",climber.getFeature().getReport());
        return v;
    }
    public void updateDashboard() {
        snapshot().forEach((key,value)->{
            if(value instanceof Boolean b) SmartDashboard.putBoolean(key,b);
            else if(value instanceof Number n) SmartDashboard.putNumber(key,n.doubleValue());
            else SmartDashboard.putString(key,String.valueOf(value));
        });
    }
}