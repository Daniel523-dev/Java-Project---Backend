package frc.robot.command;
import edu.wpi.first.wpilibj2.command.Command;
import frc.robot.feature.ClimberFeature;
import frc.robot.subsystem.ClimberSubsystem;
public final class ClimberCommand extends Command {
    private final ClimberSubsystem climber;
    private final ClimberFeature.Direction direction;
    public ClimberCommand(ClimberSubsystem climber, ClimberFeature.Direction direction) {
        this.climber = climber;
        this.direction = direction;
        addRequirements(climber);
    }
    @Override
    public void initialize() {
        if (direction == ClimberFeature.Direction.EXTEND) climber.extend();
        else if (direction == ClimberFeature.Direction.RETRACT) climber.retract();
        else climber.stop();
    }
    @Override public void execute() {}
    @Override
    public void end(boolean interrupted) {
        climber.stop();
    }
    @Override public boolean isFinished() { return false; }
}