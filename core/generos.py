"""Uma palavra para cada gênero (escrita de interface, 2026-12-17).

O texto que fala de alguém concorda com o gênero dessa pessoa: "Bem-vinda", "Bem-vindo" ou, sem gênero conhecido,
"Boas-vindas". Quem decide é um lugar só, para nenhuma tela inventar a sua regra. A forma neutra é uma construção
sem gênero ("Cadastro de Ana salvo"), nunca uma barra, "(a)", "x" ou "@".

`core` não conhece domínio: quem é "alguém" é qualquer objeto com o atributo `tratamento` ("feminino", "masculino"
ou "neutro"). A conta guarda a escolha (`Psicologo.tratamento`); o paciente a deriva do gênero cadastrado
(`Paciente.tratamento`). Qualquer outra coisa, inclusive nada, é neutro.
"""

FEMININO = "feminino"
MASCULINO = "masculino"
NEUTRO = "neutro"


def tratamento_de(alguem) -> str:
    """"feminino", "masculino" ou "neutro". Aceita a pessoa, o próprio valor, ou `None`."""
    valor = alguem if isinstance(alguem, str) else getattr(alguem, "tratamento", NEUTRO)
    return valor if valor in (FEMININO, MASCULINO) else NEUTRO


def generizar(alguem, feminino: str, masculino: str, neutro: str) -> str:
    """A forma que concorda com `alguem`: `generizar(paciente, "Esta paciente", "Este paciente", "Este cadastro")`."""
    return {FEMININO: feminino, MASCULINO: masculino}.get(tratamento_de(alguem), neutro)
