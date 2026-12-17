from db import sem_acento, somente_digitos, cpf_valido, limpar_doc, cnpj_valido


def _campo(id_, valor):
    return f"{id_}{len(valor):02d}{valor}"


def _crc16(texto):
    crc = 0xFFFF
    for b in texto.encode("utf-8"):
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"


def _limpo(texto, limite):
    t = sem_acento(texto).upper()
    t = "".join(c for c in t if c.isalnum() or c == " ").strip()
    return t[:limite] or "NA"


def chave_pix(chave):
    chave = (chave or "").strip()
    if "@" in chave:
        return chave.lower()
    if chave.startswith("+"):
        return "+" + somente_digitos(chave)
    sem_pontuacao = "".join(c for c in chave if c not in ".-/ ()")
    if len(sem_pontuacao) == 14 and cnpj_valido(sem_pontuacao):
        return limpar_doc(sem_pontuacao)
    if sem_pontuacao.isdigit():
        if len(sem_pontuacao) == 11 and cpf_valido(sem_pontuacao):
            return sem_pontuacao
        if len(sem_pontuacao) in (10, 11):
            return "+55" + sem_pontuacao
        if len(sem_pontuacao) in (12, 13) and sem_pontuacao.startswith("55"):
            return "+" + sem_pontuacao
    return chave


def tipo_chave(chave):
    c = chave_pix(chave)
    if not c:
        return ""
    if "@" in c:
        return "E-mail"
    if c.startswith("+"):
        return "Celular"
    if len(c) == 11 and c.isdigit():
        return "CPF"
    if len(c) == 14:
        return "CNPJ"
    return "Chave aleatória"


def payload(chave, nome, cidade, valor_centavos, txid="***"):
    if not chave or not cidade:
        return None
    conta = _campo("00", "br.gov.bcb.pix") + _campo("01", chave_pix(chave))
    txid = "".join(c for c in txid if c.isalnum())[:25] or "***"
    corpo = (
        _campo("00", "01")
        + _campo("26", conta)
        + _campo("52", "0000")
        + _campo("53", "986")
        + (_campo("54", f"{valor_centavos // 100}.{valor_centavos % 100:02d}") if valor_centavos > 0 else "")
        + _campo("58", "BR")
        + _campo("59", _limpo(nome, 25))
        + _campo("60", _limpo(cidade, 15))
        + _campo("62", _campo("05", txid))
        + "6304"
    )
    return corpo + _crc16(corpo)
