"""Alloma's documented apostrophe normalization, including split stream tokens."""
import re


def encode_alloma(text):
    return re.sub(r"[’‘‚‛ʻʼʽʾʿˈˊˋˌˍ'`]", "APST", text)


class AllomaDecoder:
    def __init__(self):
        self.pending = ""

    def feed(self, text):
        value = self.pending + text
        self.pending = ""
        for length in [3, 2, 1]:
            if value.endswith("APST"[:length]):
                self.pending = value[-length:]
                value = value[:-length]
                break
        return value.replace("APST", "'")

    def finish(self):
        value = self.pending
        self.pending = ""
        return value
