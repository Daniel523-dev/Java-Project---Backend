package frc.robot;
import edu.wpi.first.wpilibj.RobotBase;
import edu.wpi.first.wpilibj.XboxController;
import edu.wpi.first.wpilibj.Encoder;
import edu.wpi.first.wpilibj.motorcontrol.PWMSparkMax;
import edu.wpi.first.wpilibj.smartdashboard.SmartDashboard;
import edu.wpi.first.wpilibj2.command.button.Trigger;
import frc.robot.command.ClimberCommand;
import frc.robot.command.ShooterCommand;
import frc.robot.feature.ClimberFeature;
import frc.robot.io.MotorIO;
import frc.robot.io.OperatorInput;
import frc.robot.io.SimMotorIO;
import frc.robot.io.WpiMotorIO;
import frc.robot.status.RobotStatusManager;
import frc.robot.subsystem.ClimberSubsystem;
import frc.robot.subsystem.ShooterSubsystem;
import frc.robot.ipc.PipeIpcBridge;
public final class RobotContainer implements AutoCloseable {
    private final XboxController controller = new XboxController(Constants.Operator.CONTROLLER_PORT);
    private final OperatorInput input = new OperatorInput(controller);
    private final ShooterSubsystem shooter;
    private final ClimberSubsystem climber;
    private final RobotStatusManager status;
    private final PipeIpcBridge ipc;
    private boolean testControlActive;
    private boolean ipcShooterActive;
    private boolean ipcClimberActive;
    public RobotContainer() {
        MotorIO shooterIO;
        MotorIO climberIO;
        if (RobotBase.isSimulation()) {
            shooterIO = new SimMotorIO(Constants.Shooter.MAX_RPM, 0.0);
            climberIO = new SimMotorIO(0.0, 30.0);
        } else {
            Encoder shooterEncoder = new Encoder(Constants.Hardware.SHOOTER_ENCODER_A, Constants.Hardware.SHOOTER_ENCODER_B);
            shooterEncoder.setDistancePerPulse(1.0 / Constants.Hardware.SHOOTER_ENCODER_PULSES_PER_REV);
            Encoder climberEncoder = new Encoder(Constants.Hardware.CLIMBER_ENCODER_A, Constants.Hardware.CLIMBER_ENCODER_B);
            climberEncoder.setDistancePerPulse(Constants.Climber.MAX_EXTENSION
                / Constants.Hardware.CLIMBER_ENCODER_PULSES_PER_100_PERCENT);
            shooterIO = new WpiMotorIO(new PWMSparkMax(Constants.Hardware.SHOOTER_PWM), shooterEncoder, 60.0, 0.0);
            climberIO = new WpiMotorIO(new PWMSparkMax(Constants.Hardware.CLIMBER_PWM), climberEncoder, 0.0, 1.0);
        }
        shooter = new ShooterSubsystem(shooterIO);
        climber = new ClimberSubsystem(climberIO);
        new Trigger(input::getAButton).whileTrue(new ShooterCommand(shooter, () -> Constants.Shooter.TEST_TARGET_RPM));
        new Trigger(input::getBButton).whileTrue(new ClimberCommand(climber, ClimberFeature.Direction.EXTEND));
        new Trigger(input::getXButton).whileTrue(new ClimberCommand(climber, ClimberFeature.Direction.RETRACT));
        status = new RobotStatusManager(shooter, climber, input);
        ipc = new PipeIpcBridge("robot-backend");
    }
    private double number(String key) {
        Object value = ipc.get(key);
        return value instanceof Number n ? n.doubleValue() : 0.0;
    }
    private boolean flag(String key) { return Boolean.TRUE.equals(ipc.get(key)); }
    private void applySharedControls() {
        Object probe = ipc.get("control_probe");
        if (probe != null) ipc.set("control_probe_ack", probe);
        boolean enabled = flag("control_enabled");
        boolean emulate = enabled && flag("controller_emulation_enabled");
        SmartDashboard.putBoolean("ipc.available", ipc.isAvailable());
        SmartDashboard.putBoolean("ipc.controlEnabled", enabled);
        SmartDashboard.putBoolean("ipc.emulationEnabled", flag("controller_emulation_enabled"));
        SmartDashboard.putNumber("ipc.controllerLeftX", number("controller_left_x"));
        SmartDashboard.putNumber("ipc.controllerLeftY", number("controller_left_y"));
        SmartDashboard.putNumber("ipc.controllerRightX", number("controller_right_x"));
        SmartDashboard.putNumber("ipc.controllerRightY", number("controller_right_y"));
        SmartDashboard.putBoolean("ipc.controllerA", flag("controller_a"));
        SmartDashboard.putBoolean("ipc.controllerB", flag("controller_b"));
        SmartDashboard.putBoolean("ipc.controllerX", flag("controller_x"));
        SmartDashboard.putBoolean("ipc.controllerY", flag("controller_y"));
        input.setEmulated(emulate,
            number("controller_left_x"), number("controller_left_y"),
            number("controller_right_x"), number("controller_right_y"),
            number("controller_left_trigger"), number("controller_right_trigger"),
            (int) number("controller_dpad"),
            flag("controller_a"), flag("controller_b"), flag("controller_x"), flag("controller_y"),
            flag("controller_lb"), flag("controller_rb"), flag("controller_back"), flag("controller_start"),
            flag("controller_ls"), flag("controller_rs"));
        if (!enabled) {
            if (testControlActive) {
                shooter.stop();
                climber.stop();
                ipcShooterActive = false;
                ipcClimberActive = false;
                testControlActive = false;
            }
            return;
        }
        testControlActive = true;
        if (!emulate) {
            Object rpmValue = ipc.get("shooter_target_rpm");
            double rpm = rpmValue instanceof Number n ? n.doubleValue() : Constants.Shooter.TEST_TARGET_RPM;
            boolean shooterRequested = flag("shooter_enabled");
            if (shooterRequested) {
                try { shooter.setTargetRPM(rpm); shooter.start(); ipcShooterActive = true; }
                catch (IllegalArgumentException error) { shooter.stop(); ipcShooterActive = false; }
            } else if (ipcShooterActive) {
                shooter.stop();
                ipcShooterActive = false;
            }
            Object directionValue = ipc.get("climber_direction");
            String direction = directionValue instanceof String s ? s.toUpperCase() : "STOP";
            switch (direction) {
                case "EXTEND" -> { climber.extend(); ipcClimberActive = true; }
                case "RETRACT" -> { climber.retract(); ipcClimberActive = true; }
                default -> {
                    if (ipcClimberActive) climber.stop();
                    ipcClimberActive = false;
                }
            }
        }
    }
    public void periodic() {
        applySharedControls();
        status.updateDashboard();
        ipc.publish(status.snapshot());
    }
    public ShooterSubsystem getShooter() { return shooter; }
    public ClimberSubsystem getClimber() { return climber; }
    @Override public void close() { shooter.stop(); climber.stop(); ipc.close(); }
}
