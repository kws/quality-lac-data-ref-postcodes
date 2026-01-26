import logging
import os
from typing import Iterable, Union

import pandas as pd
from pathlib import Path

import brotli
import msgpack

alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

_dtypes = {
    "pcd": "str",
    "oseast1m": "float64",
    "osnrth1m": "float64",
    "laua": "category",
    "pcd_abbr": "str",
}
columns = list(_dtypes.keys())

logger = logging.getLogger(__name__)


class Postcodes:
    _read = set()
    _data_dir = Path(__file__).parent
    _df = pd.DataFrame({c: pd.Series(dtype=t) for c, t in _dtypes.items()})
    _df_la = None

    def __init__(self, data_dir: Union[Path, str] = None):
        if data_dir is not None:
            self._data_dir = Path(data_dir)
        elif os.getenv("QLACREF_DATA_DIR") is not None:
            self._data_dir = Path(os.environ["QLACREF_DATA_DIR"])

    def _get_filename(self, letter):
        return self._data_dir / f"postcodes_{letter}.msgpack.br"

    def _read_msgpack(self, letter):
        filename = self._get_filename(letter)
        logger.debug(f"Opening {filename}")
        with open(filename, "rb") as file:
            compressed = file.read()
            unpacked = brotli.decompress(compressed)
            data = msgpack.unpackb(unpacked, raw=False)
            return pd.DataFrame(data["data"], columns=data["columns"])

    @property
    def dataframe(self) -> pd.DataFrame:
        return self._df

    @property
    def dataframe_local_authorities(self) -> pd.DataFrame:
        if self._df_la is None:
            self._df_la = self.load_local_authorities()
        return self._df_la

    def load_postcodes(self, letters: Iterable[str]):
        if os.getenv("QLAC_DISABLE_PC"):
            return
        dataframes = [self._df]
        to_load = set([letter.upper() for letter in letters]) - self._read
        logger.info(f"Loading {to_load}")
        for letter in to_load:
            if letter in self._read:
                continue
            try:
                df = self._read_msgpack(letter)
                logger.debug(f"Read {df.shape[0]} postcodes from {letter}")
                dataframes.append(df)
            except (ValueError, FileNotFoundError):
                logger.debug(f"File not found for {letter}")
                pass

        if len(dataframes) > 1:
            logger.debug(f"Concateting {len(dataframes)} dataframes")
            self._df = pd.concat(dataframes)
            self._df.reset_index(drop=True, inplace=True)
            logger.debug("Creating abbreviations")
            self._df["pcd_abbr"] = self._df["pcd"].str.replace(" ", "")
            logger.debug("Done")
            self._read = self._read | to_load

    def load_all(self):
        self.load_postcodes(alphabet)

    def load_local_authorities(self):
        filename = self._data_dir / "local_authorities.msgpack.br"
        logger.debug(f"Opening {filename}")
        with open(filename, "rb") as file:
            compressed = file.read()
            unpacked = brotli.decompress(compressed)
            data = msgpack.unpackb(unpacked, raw=False)
            return pd.DataFrame(data["data"], columns=data["columns"])

    def search(self, partial_postcode: str):
        assert (
            len(partial_postcode) >= 1
        ), "Partial postcode must be at least one letter"
        partial_postcode = partial_postcode.strip().upper().replace(" ", "")
        self.load_postcodes(partial_postcode[0])
        result = self._df[self._df.pcd_abbr.str.startswith(partial_postcode)]
        return result

    def search_local_authorities(self, search_term: str):
        return self.dataframe_local_authorities[
            (
                self.dataframe_local_authorities.LAD25NM.str.contains(
                    search_term, case=False, na=False
                )
            )
            | (
                self.dataframe_local_authorities.LAD25NMW.str.contains(
                    search_term, case=False, na=False
                )
            )
            | (
                self.dataframe_local_authorities.LAD25CD.str.contains(
                    search_term, case=False, na=False
                )
            )
        ]

    def postcodes_by_local_authority(self, local_authority_code: str):
        df_la = self.dataframe_local_authorities.set_index("LAD25CD")
        df_la = df_la.loc[local_authority_code]
        if df_la.empty:
            raise ValueError(f"Local authority code {local_authority_code} not found")
        starting_letters = df_la.starting_letters
        self.load_postcodes(starting_letters)
        return self._df[self._df.laua == local_authority_code]

    def distance_between(self, postcode1: str, postcode2: str):
        import numpy as np

        df_pc1 = self.search(postcode1)
        df_pc2 = self.search(postcode2)
        if df_pc1.empty or df_pc2.empty:
            raise ValueError("One or both postcodes not found")

        if df_pc1.shape[0] > 1 or df_pc2.shape[0] > 1:
            raise ValueError("Multiple postcodes found for one or both postcodes")

        pc1_osgrid1m = df_pc1.oseast1m.iloc[0]
        pc1_osnrth1m = df_pc1.osnrth1m.iloc[0]
        pc2_osgrid1m = df_pc2.oseast1m.iloc[0]
        pc2_osnrth1m = df_pc2.osnrth1m.iloc[0]

        # Locations are given in UK National Grid coordinates (EPSG:27700)
        distance = np.sqrt(
            (pc1_osgrid1m - pc2_osgrid1m) ** 2 + (pc1_osnrth1m - pc2_osnrth1m) ** 2
        )

        return distance
