"""OCPP data models for the simulation ecosystem."""
from dataclasses import dataclass, field
from typing import Optional, List, Dict
from datetime import datetime
from .enums import ChargePointStatus, AuthorizationStatus, ChargePointErrorCode


@dataclass
class Connector:
    """A single connector on a charge point."""
    connector_id: int
    status: ChargePointStatus = ChargePointStatus.AVAILABLE
    error_code: ChargePointErrorCode = ChargePointErrorCode.NO_ERROR
    meter_wh: float = 0.0
    transaction_id: Optional[int] = None
    id_tag: Optional[str] = None
    charging_power_w: float = 0.0

    @property
    def is_charging(self) -> bool:
        return self.status == ChargePointStatus.CHARGING

    @property
    def is_available(self) -> bool:
        return self.status == ChargePointStatus.AVAILABLE


@dataclass
class ChargePoint:
    """Simulated Charge Point state."""
    cp_id: str = "CS001"
    vendor: str = "WorkshopDIY"
    model: str = "SimStation-1"
    serial_number: str = "SIM-001"
    firmware_version: str = "1.0.0"
    num_connectors: int = 2
    connectors: Dict[int, Connector] = field(default_factory=dict)
    registered: bool = False
    heartbeat_interval: int = 300
    meter_value_interval: int = 60
    config: Dict[str, str] = field(default_factory=dict)
    next_transaction_id: int = 1000
    local_auth_list: Dict[str, str] = field(default_factory=dict)
    local_list_version: int = 0

    def __post_init__(self):
        if not self.connectors:
            for i in range(1, self.num_connectors + 1):
                self.connectors[i] = Connector(connector_id=i)
        if not self.config:
            self.config = {
                "HeartbeatInterval": str(self.heartbeat_interval),
                "MeterValueSampleInterval": str(self.meter_value_interval),
                "NumberOfConnectors": str(self.num_connectors),
                "AuthorizeRemoteTxRequests": "true",
                "LocalPreAuthorize": "false",
                "ConnectionTimeOut": "60",
                "ClockAlignedDataInterval": "0",
                "MeterValuesAlignedData": "Energy.Active.Import.Register",
                "MeterValuesSampledData": "Energy.Active.Import.Register,Power.Active.Import,Current.Import,Voltage,SoC",
                "SupportedFeatureProfiles": "Core,SmartCharging,LocalAuthListManagement,FirmwareManagement,RemoteTrigger,Reservation",
            }


@dataclass
class Transaction:
    """An active or completed charging transaction."""
    transaction_id: int
    connector_id: int
    id_tag: str
    meter_start: float
    start_time: datetime = field(default_factory=datetime.utcnow)
    meter_stop: Optional[float] = None
    stop_time: Optional[datetime] = None
    stop_reason: Optional[str] = None

    @property
    def is_active(self) -> bool:
        return self.meter_stop is None

    @property
    def energy_wh(self) -> float:
        if self.meter_stop is not None:
            return self.meter_stop - self.meter_start
        return 0.0

    @property
    def duration_seconds(self) -> float:
        end = self.stop_time or datetime.utcnow()
        return (end - self.start_time).total_seconds()


@dataclass
class IdTagInfo:
    """Authorization result for an idTag."""
    status: AuthorizationStatus = AuthorizationStatus.ACCEPTED
    expiry_date: Optional[str] = None
    parent_id_tag: Optional[str] = None

    def to_dict(self) -> dict:
        d = {"status": self.status.value}
        if self.expiry_date:
            d["expiryDate"] = self.expiry_date
        if self.parent_id_tag:
            d["parentIdTag"] = self.parent_id_tag
        return d


@dataclass
class MeterValue:
    """A single meter value sample."""
    timestamp: str
    sampled_values: List[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"timestamp": self.timestamp, "sampledValue": self.sampled_values}

    @staticmethod
    def create_sample(value: float, measurand: str = "Energy.Active.Import.Register",
                      unit: str = "Wh", location: str = "Outlet") -> dict:
        return {"value": str(int(value)), "measurand": measurand, "unit": unit, "location": location}


@dataclass
class ChargingProfile:
    """OCPP Charging Profile."""
    profile_id: int
    stack_level: int = 0
    purpose: str = "TxProfile"
    kind: str = "Absolute"
    schedule_periods: List[dict] = field(default_factory=list)
    rate_unit: str = "A"

    def to_dict(self) -> dict:
        return {
            "chargingProfileId": self.profile_id,
            "stackLevel": self.stack_level,
            "chargingProfilePurpose": self.purpose,
            "chargingProfileKind": self.kind,
            "chargingSchedule": {
                "chargingRateUnit": self.rate_unit,
                "chargingSchedulePeriod": self.schedule_periods
            }
        }


@dataclass 
class Reservation:
    """A connector reservation."""
    reservation_id: int
    connector_id: int
    id_tag: str
    expiry_date: str

    def is_expired(self) -> bool:
        try:
            exp = datetime.fromisoformat(self.expiry_date.replace("Z", "+00:00"))
            return datetime.utcnow() > exp.replace(tzinfo=None)
        except Exception:
            return False
