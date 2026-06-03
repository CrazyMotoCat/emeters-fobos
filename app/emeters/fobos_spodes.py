import os
import datetime
from pathlib import Path

from logger import *
from constants import APP_FILES_DIR
from emeters.emeter_exceptions import *
from emeters.emeter import Emeter
from spodes.SpodesSerial import SpodesSerial
from spodes.gurux_dlms.enums import ObjectType
from spodes.gurux_dlms.objects.GXDLMSObjectCollection import GXDLMSObjectCollection
from spodes.gurux_dlms.secure.GXDLMSSecureClient import GXDLMSSecureClient
from spodes.gurux_dlms.GXDateTime import GXDateTime
from spodes.gurux_dlms.enums import Authentication, InterfaceType
from spodes.SpodesReader import SpodesReader
from spodes.spodes_params_config import SpodesParamsConfig


class FobosSpodes(Emeter):
    DEVICE_TYPE = 'fobos_spodes'
    SPODES_PARAMS_CONFIG_FILE = 'fobos_spodes_params_conf.yaml'
    # WB template для фобос 3Т использует LOW уровень с DLMS client address 32, адрес 48 и пароль конфигуратор не дадут сетевики 100%
    CLIENT_ADDRESS = 32

    def __init__(self, device_name: str, address: int, read_timeout_ms: int, msg_type: str, refresh_time: int = 0, params_config_path: str = None) -> None:
        super().__init__(device_name, FobosSpodes.DEVICE_TYPE, address, msg_type, refresh_time)
        self.media = SpodesSerial()
        server_address = self.__convert_address(address, 1)
        self.client = GXDLMSSecureClient(useLogicalNameReferencing=True, clientAddress=FobosSpodes.CLIENT_ADDRESS, serverAddress=server_address, forAuthentication=Authentication.LOW, password='Reader', interfaceType=InterfaceType.HDLC)
        self.reader = None
        self.session_started = False
        self.params_file = str(Path.home()) + APP_FILES_DIR + self.__get_params_file_name()
        params_config = SpodesParamsConfig(params_config_path + FobosSpodes.SPODES_PARAMS_CONFIG_FILE)
        self.device_params = params_config.get_device_params('fobos')
        if len(self.device_params) == 0:
            raise Exception('Spodes params file loading error')
        self.device_objects_are_loaded = False
        if os.path.exists(self.params_file):
            try:
                c = GXDLMSObjectCollection.load(self.params_file)
                self.client.objects.extend(c)
                if self.client.objects:
                    self.device_objects_are_loaded = True
            finally:
                pass
        else:
            app_dir = str(Path.home()) + APP_FILES_DIR
            if not os.path.exists(app_dir):
                try:
                    os.mkdir(app_dir)
                finally:
                    pass

    def __start_session_check(self):
        if not self.session_started:
            raise SessionError()

    def __end_session_check(self, exception):
        if self.session_started:
            self.end_session()
        raise exception

    def start_session(self) -> None:
        if not self.session_started:
            self.media.serial_port = self.serial_port
            self.media.open()
            self.client.serverAddress = self.__convert_address(self.address, 1)
            self.reader = SpodesReader(self.client, self.media, None)
            try:
                self.reader.initializeConnection()
                if not self.device_objects_are_loaded:
                    log.info(f'{self.device_name}: start loading params list from device (about 2 minutes)...')
                    self.reader.getAssociationView()
                    self.reader.readScalerAndUnits()
                    self.client.objects.save(self.params_file)
                    self.device_objects_are_loaded = True
                    log.info('   ... finished')
                self.session_started = True
            finally:
                pass

    def end_session(self) -> None:
        if self.serial_port == None:
            raise Exception('Serial port is not selected.')
        if not self.serial_port.is_open:
            raise Exception('Serial port is not opened.')
        if self.session_started:
            self.reader.close()
            self.media.close()
            self.reader = None
            self.session_started = False

    def read_time(self) -> tuple:
        try:
            dt = None
            day_of_week = None
            winter_summer = None
            obj = self.__get_param('timestamp')
            if obj != None:
                ts = self.__read_object(obj, 2).value
                dt = datetime.datetime(year=ts.date().year, month=ts.date().month, day=ts.date().day, hour=ts.time().hour, minute=ts.time().minute, second=ts.time().second)
                day_of_week = ts.date().weekday()
                status = int(self.__read_object(obj, 4))
                if status == 0:
                    winter_summer = Emeter.SEASON_WINTER
                elif status == 1:
                    winter_summer = Emeter.SEASON_SUMMER
            else:
                obj = self.__get_param('time')
                if obj != None:
                    read_time_array = self.__read_object(obj, 2).array()
                    obj = self.__get_param('date')
                    if obj == None:
                        return (None, None, None)
                    read_date_array = self.__read_object(obj, 2).array()
                    if read_date_array == None or read_time_array == None or len(read_date_array) < 5 or len(read_time_array) < 4:
                        raise ComError(f'Date-time read error: {read_date_array} {read_time_array}')
                    year = int(read_date_array[0]) << 8
                    year += int(read_date_array[1])
                    month = int(read_date_array[2])
                    day = int(read_date_array[3])
                    day_of_week = int(read_date_array[4]) - 1
                    hour = int(read_time_array[0])
                    minutes = int(read_time_array[1])
                    seconds = int(read_time_array[2])
                    dt = datetime.datetime(year, month, day, hour, minutes, seconds)
            return (dt, day_of_week, winter_summer)
        except Exception as e:
            self.__end_session_check(e)

    def read_state(self) -> int:
        obj = self.__get_param('state-code')
        if obj == None:
            return
        state_bytes = self.__read_object(obj, 2)
        state = int.from_bytes(state_bytes, byteorder='big', signed=False)
        return state

    def read_k_transforms(self) -> tuple:
        obj = self.__get_param('k-current')
        if obj == None:
            return (None, None)
        ki = self.__read_object(obj, 2)
        obj = self.__get_param('k-voltage')
        if obj == None:
            return (None, None)
        kv = self.__read_object(obj, 2)
        return (int(kv), int(ki))

    def read_passport(self) -> tuple:
        sn = None
        date_manufacture = None
        fw = None
        model = None
        obj = self.__get_param('sn')
        if obj != None:
            sn = self.__read_object(obj, 2)
        obj = self.__get_param('manufacturing')
        if obj != None:
            date_str = self.__read_object(obj, 2)
            date_manufacture = datetime.datetime.strptime(date_str, '%d.%m.%Y')
            date_manufacture = str(date_manufacture.date())
        obj = self.__get_param('model')
        if obj != None:
            model = self.__read_object(obj, 2)
        obj = self.__get_param('fw-version')
        if obj != None:
            fw = self.__read_object(obj, 2)
        return (sn, date_manufacture, fw, model)

    def read_calc_date(self) -> tuple:
        obj = self.__get_param('calc-day')
        if obj == None:
            return (None, None)
        reply = str(self.__read_object(obj, 4)[0])
        day = int(reply[1:3])
        hour = int(reply[4:6])
        return (day, hour)

    def read_U(self, phase_num: int) -> float:
        if phase_num not in (1, 2, 3):
            raise InputParamsError('Incorrect input phase num value')
        param_names = ['Urms L1', 'Urms L2', 'Urms L3']
        obj = self.__get_param(param_names[phase_num - 1])
        if obj == None:
            return
        return float(self.__read_object(obj, 2))

    def read_I(self, phase_num: int) -> float:
        if phase_num not in (1, 2, 3):
            raise InputParamsError('Incorrect input phase num value')
        param_names = ['Irms L1', 'Irms L2', 'Irms L3']
        obj = self.__get_param(param_names[phase_num - 1])
        if obj == None:
            return
        return float(self.__read_object(obj, 2))

    def read_P(self) -> tuple:
        return self.__read_quad_values(['Total P', 'P L1', 'P L2', 'P L3'])

    def read_Q(self) -> tuple:
        return self.__read_quad_values(['Total Q', 'Q L1', 'Q L2', 'Q L3'])

    def read_S(self) -> tuple:
        return self.__read_quad_values(['Total S', 'S L1', 'S L2', 'S L3'])

    def read_PF(self) -> tuple:
        return self.__read_quad_values(['Total PF', 'PF L1', 'PF L2', 'PF L3'])

    def read_frequency(self) -> float:
        obj = self.__get_param('Frequency')
        if obj == None:
            return
        reply = self.__read_object(obj, 2)
        return float(reply)

    def read_angle(self, angle_number: int) -> float:
        if angle_number not in (1, 2, 3):
            raise InputParamsError('Incorrect input phase num value')
        param_names = ['Voltage angle L1', 'Voltage angle L2', 'Voltage angle L3']
        obj = self.__get_param(param_names[angle_number - 1])
        if obj == None:
            return
        return float(self.__read_object(obj, 2))

    def read_all_energy(self) -> tuple:
        return self.__read_pair_values(['AP', 'RP'])

    def read_all_energy_by_tariff(self, tariff: int) -> tuple:
        if tariff not in range(1, 5):
            raise InputParamsError(f'Incorrect input tariff value {tariff}')
        param_names_ap = ['AP-t1', 'AP-t2', 'AP-t3', 'AP-t4']
        param_names_rp = ['RP-t1', 'RP-t2', 'RP-t3', 'RP-t4']
        return self.__read_tariff_pair(param_names_ap, param_names_rp, tariff)

    def read_power_profile(self, date_start: datetime.datetime, date_end: datetime.datetime) -> list:
        if date_end <= date_start:
            raise InputParamsError(f'Read power profile: incorrect dates: start {date_start}, end {date_end}.')
        return []

    def read_cur_year_start_energy(self) -> tuple:
        return self.__unsupported_energy_pair()

    def read_cur_year_start_energy_by_tariff(self, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_cur_year_sum_energy(self) -> tuple:
        return self.__unsupported_energy_pair()

    def read_cur_year_sum_energy_by_tariff(self, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_prev_year_start_energy(self) -> tuple:
        return self.__unsupported_energy_pair()

    def read_prev_year_start_energy_by_tariff(self, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_prev_year_sum_energy(self) -> tuple:
        return self.__unsupported_energy_pair()

    def read_prev_year_sum_energy_by_tariff(self, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_month_start_energy(self, month: int) -> tuple:
        return self.__unsupported_energy_pair()

    def read_month_start_energy_by_tariff(self, month: int, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_month_sum_energy(self, month: int) -> tuple:
        return self.__unsupported_energy_pair()

    def read_month_sum_energy_by_tariff(self, month: int, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_cur_day_start_energy(self) -> tuple:
        return self.__unsupported_energy_pair()

    def read_cur_day_start_energy_by_tariff(self, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_cur_day_sum_energy(self) -> tuple:
        return self.__unsupported_energy_pair()

    def read_cur_day_sum_energy_by_tariff(self, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_prev_day_start_energy(self) -> tuple:
        return self.__unsupported_energy_pair()

    def read_prev_day_start_energy_by_tariff(self, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def read_prev_day_sum_energy(self) -> tuple:
        return self.__unsupported_energy_pair()

    def read_prev_day_sum_energy_by_tariff(self, tariff: int) -> tuple:
        return self.__unsupported_tariff_energy_pair(tariff)

    def write_time(self, dt: datetime.datetime, winter_simmer: int) -> bool:
        return False

    def write_time_shift(self, dt) -> bool:
        return False

    def write_coefficients(self, k_u: int, k_i: int) -> bool:
        if k_u is None or (k_i is None or k_u <= 0) or k_i <= 0:
            raise InputParamsError('Incorrect coefficients values')
        return False

    def __read_quad_values(self, param_names):
        values = []
        for param in param_names:
            obj = self.__get_param(param)
            if obj == None:
                values.append(None)
            else:
                values.append(float(self.__read_object(obj, 2)))
        return tuple(values)

    def __read_pair_values(self, param_names):
        values = []
        for param in param_names:
            obj = self.__get_param(param)
            if obj == None:
                values.append(None)
            else:
                values.append(float(self.__read_object(obj, 2)))
        return tuple(values)

    def __read_tariff_pair(self, param_names_ap, param_names_rp, tariff):
        obj = self.__get_param(param_names_ap[tariff - 1])
        if obj == None:
            ap = None
        else:
            ap = float(self.__read_object(obj, 2))
        obj = self.__get_param(param_names_rp[tariff - 1])
        if obj == None:
            rp = None
        else:
            rp = float(self.__read_object(obj, 2))
        return (ap, rp)

    def __unsupported_energy_pair(self):
        return (None, None)

    def __unsupported_tariff_energy_pair(self, tariff):
        if tariff not in range(1, 5):
            raise InputParamsError(f'Incorrect input tariff value {tariff}')
        return (None, None)

    def __read_object(self, obj, atribute):
        self.__start_session_check()
        val = self.reader.read(obj, atribute)
        if isinstance(val, list):
            buf = val
        else:
            buf = self.reader.showValue(atribute, val)
        return buf

    def __get_param(self, param_name):
        for param in self.device_params:
            if param['name'] == param_name:
                param_addr = param['address']
                obj = self.client.objects.findByLN(ObjectType.NONE, param_addr)
                return obj

    def __get_params_file_name(self):
        return 'fobos_spodes_params_' + str(self.address) + '.xml'

    def __convert_address(self, phys_address, logic_address):
        address = logic_address
        if logic_address < 128:
            if phys_address > 0:
                shift = 7 if phys_address < 128 else 14
                address = logic_address << shift
        else:
            address = address << 14
        address += phys_address
        return address
