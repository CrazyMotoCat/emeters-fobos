import yaml
import os.path
from logger import *

class SpodesParamsConfig:

    def __init__(self, file_path):
        self.config_path = file_path
        self.__parse_config()

    def __parse_config(self):
        if not os.path.exists(self.config_path):
            raise Exception(f'Spodes params config file is not found {self.config_path}')
        with open(self.config_path, 'r') as file:
            data = yaml.safe_load(file)
        self.spodes_devices = data.get('spodes_devices', None)

    def get_device_params(self, device_type):
        if self.spodes_devices == None:
            return
        result_params = []
        for dev in self.spodes_devices:
            cur_dev_type = dev.get('device_type', None)
            if cur_dev_type != None:
                if device_type == cur_dev_type:
                    params_list = dev['params_spec']
                    for group in params_list:
                        group_params = group['params']
                        for param in group_params:
                            param_name = param.get('name', None)
                            result_params.append({'name': param_name, 'address': param['address']})
        return result_params



