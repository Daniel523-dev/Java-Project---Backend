package frc.robot.command;
import java.util.function.DoubleSupplier;
import edu.wpi.first.wpilibj2.command.Command;
import frc.robot.subsystem.ShooterSubsystem;
public final class ShooterCommand extends Command {
    private final ShooterSubsystem shooter;
    private final DoubleSupplier targetRPM;
    public ShooterCommand(ShooterSubsystem shooter, DoubleSupplier targetRPM) {
        this.shooter = shooter;
        this.targetRPM = targetRPM;
        addRequirements(shooter);
    }
    @Override
    public void initialize() {
        shooter.setTargetRPM(targetRPM.getAsDouble());
        shooter.start();
    }
    @Override public void execute() {}
    @Override
    public void end(boolean interrupted) {
        shooter.stop();
    }
    @Override public boolean isFinished() { return false; }
}