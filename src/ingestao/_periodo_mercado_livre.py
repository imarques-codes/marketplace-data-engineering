"""Eu represento períodos de consulta em UTC com início inclusivo e fim exclusivo."""

from dataclasses import dataclass
from datetime import datetime, timezone

from src.ingestao._cliente_mercado_livre import RespostaInvalidaMercadoLivre


@dataclass(frozen=True)
class PeriodoConsulta:
    inicio: datetime
    fim: datetime

    def __post_init__(self):
        if any(
            not isinstance(data, datetime) or data.utcoffset() is None
            for data in (self.inicio, self.fim)
        ):
            raise ValueError("Os limites do período devem incluir o fuso horário.")

        inicio = self.inicio.astimezone(timezone.utc)
        fim = self.fim.astimezone(timezone.utc)
        if inicio >= fim:
            raise ValueError("O fim do período deve ser posterior ao início.")

        object.__setattr__(self, "inicio", inicio)
        object.__setattr__(self, "fim", fim)


def ler_data_api(valor) -> datetime:
    """Eu normalizo datas da API em UTC e rejeito valores sem fuso explícito."""
    if isinstance(valor, str):
        try:
            data = datetime.fromisoformat(valor)
            if data.utcoffset() is not None:
                return data.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    raise RespostaInvalidaMercadoLivre("Data inválida ou sem fuso na resposta.")
