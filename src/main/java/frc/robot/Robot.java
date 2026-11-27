package frc.robot;
import edu.wpi.first.wpilibj.TimedRobot;
import edu.wpi.first.wpilibj2.command.CommandScheduler;
public final class Robot extends TimedRobot {
    private RobotContainer container;
    @Override
    public void robotInit() {
        container = new RobotContainer();
        Runtime.getRuntime().addShutdownHook(new Thread(container::close, "robot-backend-shutdown"));
    }
    @Override
    public void robotPeriodic() {
        if (container != null) container.periodic();
        CommandScheduler.getInstance().run();
    }
    @Override
    public void disabledInit() {
        CommandScheduler.getInstance().cancelAll();
    }
}