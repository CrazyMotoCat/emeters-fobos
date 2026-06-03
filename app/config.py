import os.path as os

import yaml
from logger import *
from constants import CONFIG_PATH, TOPICS_REMAP_CONFIG_PATH, CONFIG_FILES_DIR
from emeters.emeter import Emeter
from emeters.mercury_230 import Mercury_230
from emeters.mercury_spodes import MercurySpodes
from emeters.fobos_spodes import FobosSpodes
from emeters.energomera_spodes import EnergomeraSpodes
from emeters.neva_mt324 import NevaMT324
from emeters.milur_adapter import MilurAdapter
from emeters.energomera_ce301 import Energomera_ce301
from emeters.set_4tm import Set_4tm
from emeters.emeters_serial_network import EMetersSerialNetwork


class Config:
    def __init__(
        self,
        config_path=CONFIG_PATH,
        topics_remap_config_path=TOPICS_REMAP_CONFIG_PATH,
        spodes_conf_dir=CONFIG_FILES_DIR,
    ):
        self.config_path = config_path
        self.topics_remap_config_path = topics_remap_config_path
        self.spodes_conf_dir = spodes_conf_dir

    def parse_config(self):
        self.topics_maps = None
        if self.topics_remap_config_path and os.exists(self.topics_remap_config_path):
            with open(self.topics_remap_config_path, "r") as file:
                data = yaml.safe_load(file)
            self.topics_maps = data.get("maps", None)

        if not os.exists(self.config_path):
            raise FileNotFoundError("config file: " + self.config_path + " does not exist")

        with open(self.config_path, "r") as file:
            data = yaml.safe_load(file)

        self.mqtt = data.get("mqtt", None)
        if self.mqtt is None or "host" not in data["mqtt"] or "port" not in data["mqtt"]:
            raise SyntaxError("Inconsistent mqtt config")

        self.networks = data.get("networks", None)
        self.system = data.get("system", {})
        if self.networks is not None:
            self.serial_networks = self.fill_emeters_serial_network()
        else:
            self.serial_networks = []

    def fill_emeters_serial_network(self) -> list:
        network_list = []
        try:
            for network in filter(lambda net: net["type"] == "emeters_serial", self.networks):
                devices = {}
                first_device_type = ""

                for i, dev in enumerate(network["devices"]):
                    device_type = dev.get("device_type", None)
                    device_name = dev.get("device_name", None)
                    scale_mode = dev.get("scale_mode", Emeter.SCALE_MODE_DEFAULT)

                    if not device_name:
                        log.error("No device_name")
                        continue

                    if not device_type:
                        log.error("No device_type in {}".format(device_name))
                        continue

                    if i > 0 and device_type != first_device_type:
                        log.error("Different device types in a single network are not allowed!")
                        continue

                    device = self.__create_device(device_type, dev, device_name, scale_mode)
                    if not device:
                        continue

                    devices[device_name] = device
                    self.__apply_topics_remap(dev, devices, device_name)

                    if i == 0:
                        first_device_type = device_type

                network_list.append(
                    EMetersSerialNetwork(
                        None,
                        devices,
                        network.get("root_topic", "/devices"),
                        network.get("command_topic", "on"),
                        network["port"],
                        network.get("baudrate", 9600),
                        network.get("bytesize", 8),
                        network.get("parity", "none"),
                        network.get("stopbits", 2),
                        network.get("type", "emeters_serial"),
                        self.system.get("controller_index", None),
                    )
                )
        except Exception as e:
            log.error("Exception while loading networks config: " + f"{e}")

        return network_list

    def __create_device(self, device_type, dev, device_name, scale_mode):
        if device_type == Mercury_230.DEVICE_TYPE:
            address = dev.get("address", None)
            read_timeout_ms = dev.get("read_timeout_ms", 1000)
            refresh_time = dev.get("refresh_time", 0)
            msg_type = dev.get("msg_type", Emeter.DEV_MSG_TYPE_SIMPLE)
            if not address:
                log.error("No address in {}".format(device_name))
                return None
            return Mercury_230(device_name, address, read_timeout_ms, msg_type, refresh_time, scale_mode)

        if device_type == MercurySpodes.DEVICE_TYPE:
            return self.__create_spodes_device(MercurySpodes, dev, device_name)

        if device_type == FobosSpodes.DEVICE_TYPE:
            return self.__create_spodes_device(FobosSpodes, dev, device_name)

        if device_type == NevaMT324.DEVICE_TYPE:
            address = dev.get("address", None)
            refresh_time = dev.get("refresh_time", 0)
            msg_type = dev.get("msg_type", Emeter.DEV_MSG_TYPE_SIMPLE)
            if not address:
                log.error("No address in {}".format(device_name))
                return None
            return NevaMT324(device_name, address, msg_type, refresh_time)

        if device_type == Energomera_ce301.DEVICE_TYPE:
            address = dev.get("address", None)
            read_timeout_ms = dev.get("read_timeout_ms", 1000)
            refresh_time = dev.get("refresh_time", 0)
            msg_type = dev.get("msg_type", Emeter.DEV_MSG_TYPE_SIMPLE)
            if not address:
                log.error("No address in {}".format(device_name))
                return None
            return Energomera_ce301(device_name, address, read_timeout_ms, msg_type, refresh_time)

        if device_type == Set_4tm.DEVICE_TYPE:
            address = dev.get("address", None)
            refresh_time = dev.get("refresh_time", 0)
            msg_type = dev.get("msg_type", Emeter.DEV_MSG_TYPE_SIMPLE)
            if not address:
                log.error("No address in {}".format(device_name))
                return None
            return Set_4tm(device_name, address, msg_type, refresh_time)

        if device_type == EnergomeraSpodes.DEVICE_TYPE:
            return self.__create_spodes_device(EnergomeraSpodes, dev, device_name)

        milur = MilurAdapter.parse_cfg_section(dev)
        if milur:
            return milur

        log.error("Wrong device_type in {}".format(device_name))
        return None

    def __create_spodes_device(self, device_class, dev, device_name):
        address = dev.get("address", None)
        read_timeout_ms = dev.get("read_timeout_ms", 1000)
        refresh_time = dev.get("refresh_time", 0)
        msg_type = dev.get("msg_type", Emeter.DEV_MSG_TYPE_SIMPLE)
        if not address:
            log.error("No address in {}".format(device_name))
            return None
        return device_class(device_name, address, read_timeout_ms, msg_type, refresh_time, self.spodes_conf_dir)

    def __apply_topics_remap(self, dev, devices, device_name):
        try:
            remap_config = dev.get("topics_remap", None)
            if not remap_config or not self.topics_maps:
                return

            for map in self.topics_maps:
                if map["name"] != remap_config:
                    continue

                topics = map.get("remapped_topics", None)
                device = devices[device_name]
                for remap_record in topics:
                    if remap_record["base"] in device.param_names_map:
                        device.param_names_map[remap_record["base"]] = remap_record["new"]
        except Exception as e:
            log.error("Exception while loading remap config: " + f"{e}")
