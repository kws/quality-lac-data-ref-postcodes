import re
from pathlib import Path
from zipfile import ZipFile

import brotli
import msgpack

import pandas as pd

POSTCODE_NAMING_PATTERN = re.compile(r".*NSPD_.*\.csv")
LOCAL_AUTHORITY_NAMING_PATTERN = re.compile(r".*Local Authority District.*\.csv")

column_mappings = {
    "pcd7": "pcd",
    "east1m": "oseast1m",
    "north1m": "osnrth1m",
    "lad25cd": "laua",
}


def find_postcode_files(data_dir: Path):
    return list(data_dir.glob("*.msgpack.br"))


def read_postcode_file(input_file: Path | str):
    with ZipFile(input_file, "r") as zipObject:
        listOfFileNames = zipObject.namelist()
        for fileName in listOfFileNames:
            if POSTCODE_NAMING_PATTERN.match(fileName):
                with zipObject.open(fileName) as file:
                    print("Parsing", fileName)
                    df = pd.read_csv(
                        file, usecols=column_mappings.keys(), low_memory=False
                    )
                    df = df.rename(columns=column_mappings)
                    return df

    raise ValueError(f"No postcode file found in Zip {input_file}")


def write_postcode_files(df: pd.DataFrame, output_dir: Path):
    df["first_letter"] = df["pcd"].str[0]
    total_size = 0
    for letter in df["first_letter"].unique():
        letter_codes = df[df.first_letter == letter]
        del letter_codes["first_letter"]
        print(
            f"Writing {letter_codes.shape[0]:6d} entries for the letter {letter}. ",
            end="",
            flush=True,
        )

        filename = output_dir / f"postcodes_{letter}.msgpack.br"
        # Convert dataframe to dict format for msgpack
        data = {
            "columns": list(letter_codes.columns),
            "data": letter_codes.to_dict(orient="list"),
        }
        # Serialize with msgpack and compress with brotli
        packed = msgpack.packb(data, use_bin_type=True)
        compressed = brotli.compress(packed)
        with open(filename, "wb") as f:
            f.write(compressed)
        size = filename.stat().st_size
        print(f"{size / 1024 / 1024:5.2f} MB \u2705", flush=True)
        total_size += size

    print()
    print(f"Total size: {total_size / 1024 / 1024:5.2f} MB 👍", flush=True)
    return total_size


def read_local_authority_file(input_file: Path | str):
    with ZipFile(input_file, "r") as zipObject:
        listOfFileNames = zipObject.namelist()
        for fileName in listOfFileNames:
            if LOCAL_AUTHORITY_NAMING_PATTERN.match(fileName):
                with zipObject.open(fileName) as file:
                    print("Parsing", fileName)
                    df = pd.read_csv(
                        file,
                        usecols=["LAD25CD", "LAD25NM", "LAD25NMW"],
                        low_memory=False,
                    )
                    return df

    raise ValueError(f"No local authority file found in Zip {input_file}")


def write_la_files(
    df_postcodes: pd.DataFrame, df_local_authorities: pd.DataFrame, output_dir: Path
):
    df_la_pc = df_postcodes.copy()
    df_la_pc["starting_letters"] = df_la_pc["pcd"].str[0]
    df_la_pc = (
        df_la_pc[["starting_letters", "laua"]].drop_duplicates().dropna(subset=["laua"])
    )
    df_la_pc = df_la_pc.groupby("laua").agg(set).reset_index()
    df_la_pc["starting_letters"] = df_la_pc["starting_letters"].apply(
        lambda s: "".join(sorted(s))
    )
    df_la_pc.rename(columns={"laua": "LAD25CD"}, inplace=True)
    df_la_pc = df_local_authorities.merge(df_la_pc, on="LAD25CD", how="left")

    filename = output_dir / "local_authorities.msgpack.br"
    # Convert dataframe to dict format for msgpack
    data = {
        "columns": list(df_la_pc.columns),
        "data": df_la_pc.to_dict(orient="list"),
    }
    # Serialize with msgpack and compress with brotli
    packed = msgpack.packb(data, use_bin_type=True)
    compressed = brotli.compress(packed)
    with open(filename, "wb") as f:
        f.write(compressed)
    size = filename.stat().st_size
    print(
        f"Wrote postcode to local authority mapping to {filename} ({size / 1024:5.2f} KB) \u2705",
        flush=True,
    )
