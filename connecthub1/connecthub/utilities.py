import os

import yaml

from connecthub.logger import get_logger

logger = get_logger()


class Utilities:
    def __init__(self, source_dir: str):
        self.source_dir = source_dir

    def read_file(self, file_name: str):
        try:
            file_full_path = os.path.join(self.source_dir, file_name)

            logger.debug(f"Reading file from path: {file_full_path}")

            with open(file_full_path) as file:
                file_content = file.read()

            logger.debug(f"file content, {file_content}")

            return file_content

        except FileNotFoundError as fe:
            logger.error(f"SQL File not found: {file_name}, {fe}")
            raise fe
        except Exception as e:
            print(f"Error reading SQL file {file_name}, {e}")
            logger.error(f"Error reading SQL file {file_name}, {e}")
            raise e

    def read_yaml_file(self, file_name: str):
        try:
            yaml_file_path = os.path.join(self.source_dir, file_name)

            logger.debug(f"Reading yaml file from path: {yaml_file_path}")

            with open(yaml_file_path, encoding="utf8") as file:
                config_file = yaml.safe_load(file)

            return config_file

        except yaml.YAMLError as exc:
            logger.error(f"Error in reading config yaml : {exc}")
            raise exc
        except FileNotFoundError as fne:
            logger.exception(f"Error is locating Config file: {fne}")
            raise fne
        except Exception as e:
            logger.exception(f"Error reading yaml file {file_name}: {e}")
            raise e
