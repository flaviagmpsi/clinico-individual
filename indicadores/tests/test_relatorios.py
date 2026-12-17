"""O relatório da clínica (E6): a lógica pura, sem banco.

- `Genero/Idade/Contagem` — o agrupamento honesto do perfil (ADR-012): o que vira rótulo, o que é respeitado como
  foi digitado, e o que conta como "não informado".
- `Dinheiro` — o formato brasileiro sem depender de locale.
- `Folha` — a seleção de blocos: o perfil só entra quando há dado; a assinatura é do psicólogo.
"""

from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.utils import timezone

from core.templatetags.formatos import reais
from indicadores import horas, relatorios
from indicadores.periodo import Periodo
from pacientes.models import Paciente


class Genero(SimpleTestCase):
    def test_conta_o_rotulo_da_lista(self):
        self.assertEqual(relatorios._genero(Paciente(genero=Paciente.Genero.MULHER)), "Mulher")
        self.assertEqual(relatorios._genero(Paciente(genero=Paciente.Genero.NAO_BINARIO)), "Não binário")

    def test_o_qual_de_outro_nao_vai_ao_relatorio(self):
        # Uma descrição única identificaria a pessoa num consultório pequeno.
        paciente = Paciente(genero=Paciente.Genero.OUTRO, genero_descricao="Agênero")
        self.assertEqual(relatorios._genero(paciente), "Outro")

    def test_vazio_fica_para_nao_informado(self):
        self.assertEqual(relatorios._genero(Paciente()), "")


class Idade(SimpleTestCase):
    def test_faixas(self):
        self.assertEqual(relatorios._faixa_etaria(0), "Até 17")
        self.assertEqual(relatorios._faixa_etaria(24), "18 a 24")
        self.assertEqual(relatorios._faixa_etaria(80), "60 ou mais")

    def test_sem_nascimento_nao_tem_faixa(self):
        self.assertEqual(relatorios._faixa_etaria(None), "")


class Contagem(SimpleTestCase):
    def test_ordena_por_tamanho_e_separa_os_vazios(self):
        contagem = relatorios._contar(["BH", "BH", "Contagem", "", "BH", ""])
        self.assertEqual(contagem.itens, [("BH", 3), ("Contagem", 1)])
        self.assertEqual(contagem.sem_dado, 2)
        self.assertTrue(contagem.tem_itens)

    def test_tudo_vazio_nao_tem_itens(self):
        contagem = relatorios._contar(["", "", ""])
        self.assertFalse(contagem.tem_itens)
        self.assertEqual(contagem.sem_dado, 3)


class Dinheiro(SimpleTestCase):
    def test_formato_brasileiro(self):
        self.assertEqual(reais(Decimal("4700.2")), "R$ 4.700,20")
        self.assertEqual(reais(Decimal("0")), "R$ 0,00")
        self.assertEqual(reais(Decimal("-3904.91")), "-R$ 3.904,91")
        self.assertEqual(reais(Decimal("1234567.89")), "R$ 1.234.567,89")


def _relatorio_falso(perfil, por_mes=True, movimento=None):
    presenca = SimpleNamespace(percentual=90, presentes=9, esperadas=10, faltas=1,
                               canceladas_pelo_cliente=0, canceladas_pelo_profissional=0, remarcadas=0)
    composicao = SimpleNamespace(semanais=2, quinzenais=1, avulsos=0)
    retrato = SimpleNamespace(presenca=presenca, composicao=composicao, pacientes_ativos=3)
    semanas = [horas.Faixa(date(2026, 11, 1), date(2026, 11, 1), "1 de nov", horas.Horas()),
               horas.Faixa(date(2026, 11, 2), date(2026, 11, 8), "2 a 8 de nov", horas.Horas(sessao_feita=600))]
    agenda = SimpleNamespace(horas=horas.HorasDoPeriodo(total=horas.Horas(sessao_feita=600), partes=semanas,
                                                        por_mes=por_mes),
                             dia_mais_cheio=("Terça", 3), horario_mais_usado=("15h", 2))
    financeiro = SimpleNamespace(receitas=Decimal("5000"), despesas=Decimal("1000"),
                                 resultado=Decimal("4000"), fluxos=[])
    movimento = movimento or relatorios.Movimento(entradas=0, saidas=[], saidas_por_tipo=[],
                                                  pico_entradas=None, pico_saidas=None)
    return relatorios.Relatorio(periodo=Periodo(2026, 11 if por_mes else None), retrato=retrato, agenda=agenda,
                                movimento=movimento, financeiro=financeiro, perfil=perfil, gerado_em=timezone.now())


class Folha(SimpleTestCase):
    def _usuario(self):
        return SimpleNamespace(nome_completo="Marina Alves", crp="04/424242", cidade="Belo Horizonte",
                               nome_clinica="", logradouro="")

    def test_perfil_vazio_nao_entra_na_folha(self):
        vazio = relatorios.Perfil(total=3, idade=relatorios.Contagem(sem_dado=3),
                                  genero=relatorios.Contagem(sem_dado=3), local=relatorios.Contagem(sem_dado=3))
        folha = relatorios.folha_de(_relatorio_falso(vazio), self._usuario())
        titulos = [t for t, _ in folha["blocos"]]
        self.assertNotIn("Perfil dos pacientes", titulos)
        self.assertEqual(titulos, ["Atendimentos e presença", "Agenda e horas trabalhadas",
                                   "Movimento de pacientes", "Financeiro"])

    def test_perfil_com_dado_entra_e_a_assinatura_e_do_psicologo(self):
        perfil = relatorios.Perfil(total=3, idade=relatorios.Contagem(itens=[("25 a 34", 3)]),
                                   genero=relatorios.Contagem(sem_dado=3), local=relatorios.Contagem(sem_dado=3))
        folha = relatorios.folha_de(_relatorio_falso(perfil), self._usuario())
        self.assertIn("Perfil dos pacientes", [t for t, _ in folha["blocos"]])
        self.assertEqual(folha["assinatura_nome"], "Marina Alves")
        self.assertEqual(folha["assinatura_crp"], "CRP 04/424242")
        self.assertFalse(folha["rascunho"])

    def test_nome_do_arquivo(self):
        self.assertEqual(relatorios.nome_do_arquivo(Periodo(2026, 11), "pdf"), "relatorio-2026-11.pdf")
        self.assertEqual(relatorios.nome_do_arquivo(Periodo(2026, None), "docx"), "relatorio-2026.docx")


class MovimentoDePacientes(SimpleTestCase):
    def test_movimento_entra_na_folha_antes_do_financeiro(self):
        vazio = relatorios.Perfil(total=3, idade=relatorios.Contagem(sem_dado=3),
                                  genero=relatorios.Contagem(sem_dado=3), local=relatorios.Contagem(sem_dado=3))
        folha = relatorios.folha_de(_relatorio_falso(vazio), Folha()._usuario())
        titulos = [t for t, _ in folha["blocos"]]
        self.assertIn("Movimento de pacientes", titulos)
        self.assertLess(titulos.index("Movimento de pacientes"), titulos.index("Financeiro"))

    def test_saida_com_motivo_sai_no_texto(self):
        saida = relatorios.Saida(caso="Marcos Vieira", tipo="Alta", iniciativa="Do psicólogo", motivo="alta por melhora")
        movimento = relatorios.Movimento(entradas=2, saidas=[saida], saidas_por_tipo=[("Alta", 1)],
                                         pico_entradas=None, pico_saidas=None)
        texto = relatorios._bloco_movimento(_relatorio_falso(None, movimento=movimento))
        self.assertIn("Novos pacientes: 2.", texto)
        self.assertIn("Encerramentos: 1 (Alta: 1).", texto)
        self.assertIn("Marcos Vieira — Alta (Do psicólogo): alta por melhora", texto)

    def test_mes_de_pico(self):
        datas = [date(2026, 3, 1), date(2026, 3, 20), date(2026, 9, 2)]
        self.assertEqual(relatorios._mes_de_pico(datas), ("Março", 2))
        self.assertIsNone(relatorios._mes_de_pico([]))
