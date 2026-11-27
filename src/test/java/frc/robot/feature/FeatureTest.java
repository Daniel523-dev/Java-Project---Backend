package frc.robot.feature;
import static org.junit.jupiter.api.Assertions.*;
import org.junit.jupiter.api.Test;
class FeatureTest {
    @Test void shooterValidatesRangeAndReportsThroughInterface() {
        ShooterFeature shooter = new ShooterFeature();
        Reportable report = shooter;
        shooter.setTargetRPM(5000);
        shooter.start();
        shooter.updateMeasuredRPM(4950);
        assertTrue(shooter.isReady());
        assertTrue(report.getReport().contains("Shooter"));
        assertThrows(IllegalArgumentException.class, () -> shooter.setTargetRPM(5001));
        assertThrows(IllegalArgumentException.class, () -> shooter.setTargetRPM(Double.NaN));
    }
    @Test void climberValidatesExtensionAndStops() {
        ClimberFeature climber = new ClimberFeature();
        Reportable report = climber;
        climber.setExtension(100);
        climber.extend();
        assertEquals(ClimberFeature.Direction.EXTEND, climber.getDirection());
        assertTrue(report.getReport().contains("Climber"));
        assertThrows(IllegalArgumentException.class, () -> climber.setExtension(-1));
        assertThrows(IllegalArgumentException.class, () -> climber.setExtension(101));
        climber.stop();
        assertEquals(ClimberFeature.Direction.STOPPED, climber.getDirection());
    }
    @Test void commonParentSupportsPolymorphism() {
        RobotFeature[] features = { new ShooterFeature(), new ClimberFeature() };
        for (RobotFeature feature : features) feature.stop();
        assertEquals("Shooter", features[0].getName());
        assertEquals("Climber", features[1].getName());
    }
}