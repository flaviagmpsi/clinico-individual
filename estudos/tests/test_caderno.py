"""O caderno de estudo de caso com banco: isolamento, ligações, sessões, casal, arquivar e exportar (ADR-148)."""

import io
import zipfile
from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from atendimentos.models import Consulta
from atendimentos.servicos import cadastrar_avulsa
from contas.models import Psicologo
from core import contexto, db
from core.models import RegistroAuditoria
from estudos import servicos
from estudos.models import Ligacao, NotaDeEstudo
from pacientes.models import Caso, Paciente
from pacientes.servicos import cadastrar_paciente, criar_caso_coletivo, motivo_para_nao_excluir

SENHA = "senha-de-teste-123"


def criar_psicologo(email, cpf, crp):
    return Psicologo.objects.create_user(
        email=email, password=SENHA, nome_completo=email, cpf=cpf,
        telefone="31988887777", crp_regiao="04", crp_numero=crp)


class Base(TransactionTestCase):
    def setUp(self):
        self.ana = criar_psicologo("ana.estudo@exemplo.com", "11111111111", "727272")
        self.bruno = criar_psicologo("bruno.estudo@exemplo.com", "22222222222", "737373")
        with contexto.como(self.ana.pk):
            self.marcos = Paciente(nome="Marcos Estudo")
            cadastrar_paciente(self.marcos)
            self.lia = Paciente(nome="Lia Estudo")
            cadastrar_paciente(self.lia)
        with contexto.como(self.bruno.pk):
            self.carla = Paciente(nome="Carla Estudo")
            cadastrar_paciente(self.carla)
            self.nota_da_carla, _ = servicos.salvar_nota(self.carla, "Segredo do Bruno", "Texto da Carla #luto")

    def como_ana(self):
        return contexto.como(self.ana.pk)

    def nota(self, titulo, texto="", paciente=None):
        with self.como_ana():
            return servicos.salvar_nota(paciente or self.marcos, titulo, texto)[0]

    def recarregar(self, nota):
        with contexto.como(nota.psicologo_id):
            return NotaDeEstudo.objects.get(pk=nota.pk)

    def sessao(self, paciente, dias_atras=7, hora=15):
        with self.como_ana():
            caso = Caso.objects.filter(participacoes__paciente=paciente).first()
            inicio = timezone.make_aware(datetime.combine(timezone.localdate() - timedelta(days=dias_atras),
                                                          datetime.min.time().replace(hour=hora)))
            return cadastrar_avulsa(caso, estado=Consulta.Estado.REALIZADA, inicio=inicio)

    def entrar(self, quem):
        self.assertTrue(self.client.login(username=quem.email, password=SENHA))


class Titulos(Base):
    def test_titulo_unico_por_paciente_sem_diferenciar_maiusculas_e_contando_arquivada(self):
        nota = self.nota("Relação com a mãe")
        with self.como_ana():
            with self.assertRaises(ValidationError):
                servicos.salvar_nota(self.marcos, "relação com a MÃE", "")
            servicos.arquivar(nota)
            with self.assertRaises(ValidationError):
                servicos.salvar_nota(self.marcos, "Relação com a mãe", "")
            # Outro paciente pode ter o mesmo título.
            servicos.salvar_nota(self.lia, "Relação com a mãe", "")

    def test_titulo_com_caractere_de_ligacao_e_recusado_no_model(self):
        with self.como_ana(), self.assertRaises(ValidationError):
            servicos.salvar_nota(self.marcos, "Mãe | pai", "")


class LigacoesEntreNotas(Base):
    def test_ligacao_resolve_e_aparece_no_que_aponta_para_ca(self):
        mae = self.nota("Mãe")
        self.nota("Sessão de abertura", "Falou muito da [[mãe]] e do trabalho.")
        with self.como_ana():
            entrada = servicos.ligacoes_de_entrada(mae)
        self.assertEqual([m.nota.titulo for m in entrada], ["Sessão de abertura"])
        self.assertIn("[[mãe]]", entrada[0].trecho)

    def test_ligacao_por_criar_resolve_quando_a_nota_nasce(self):
        origem = self.nota("Hipóteses", "Ver [[Irmão mais velho]].")
        with self.como_ana():
            self.assertTrue(servicos.ligacoes_de_saida(origem)[0].por_criar)
        irmao = self.nota("Irmão mais velho")
        with self.como_ana():
            self.assertEqual(servicos.ligacoes_de_saida(origem)[0].nota, irmao)

    def test_renomear_atualiza_as_outras_notas_pela_trilha(self):
        mae = self.nota("Mãe")
        a = self.nota("A", "Ver [[Mãe]] e [[mãe|a mãe]].")
        self.nota("B", "Nada a ver com mãe.")
        with self.como_ana():
            _, atualizadas = servicos.salvar_nota(self.marcos, "Relação com a mãe", "", nota=mae)
            a = NotaDeEstudo.objects.get(pk=a.pk)
            alteracoes = RegistroAuditoria.objects.filter(
                alvo="estudos.notadeestudo", alvo_id=a.pk, acao=RegistroAuditoria.Acao.ALTERAR)
            self.assertEqual(atualizadas, 1)
            self.assertEqual(a.texto, "Ver [[Relação com a mãe]] e [[Relação com a mãe|a mãe]].")
            self.assertEqual(alteracoes.count(), 1)
            self.assertEqual(alteracoes.first().campos, ["texto"])
            self.assertEqual(servicos.ligacoes_de_saida(a)[0].nota, mae)

    def test_mencao_sem_ligacao_e_ligar(self):
        irmao = self.nota("Irmão mais velho")
        origem = self.nota("Sessão de abertura", "Contou do irmão mais velho de novo.")
        with self.como_ana():
            self.assertEqual([m.nota for m in servicos.mencoes_sem_ligacao(irmao)], [origem])
            self.assertTrue(servicos.ligar_mencao(irmao, origem))
            self.assertEqual(servicos.mencoes_sem_ligacao(irmao), [])
            self.assertEqual([m.nota for m in servicos.ligacoes_de_entrada(irmao)], [origem])

    def test_arquivar_some_da_lista_e_restaurar_religa(self):
        mae = self.nota("Mãe")
        origem = self.nota("A", "[[Mãe]]")
        with self.como_ana():
            servicos.arquivar(mae)
            self.assertNotIn(mae, servicos.notas_ativas(self.marcos))
            self.assertEqual(servicos.ligacoes_de_saida(origem)[0].nota, mae)   # continua resolvida: título reservado
            self.assertTrue(NotaDeEstudo.objects.get(pk=mae.pk).arquivada)
            servicos.restaurar(mae)
            self.assertIn(mae, servicos.notas_ativas(self.marcos))


class LigacaoParaSessao(Base):
    def test_sessao_cadastrada_resolve_pela_data(self):
        consulta = self.sessao(self.marcos, dias_atras=3)
        data = timezone.localtime(consulta.inicio)
        nota = self.nota("Hipóteses", f"Desde a [[Sessão {data:%d/%m/%Y}]].")
        with self.como_ana():
            self.assertEqual(servicos.ligacoes_de_saida(nota)[0].consulta, consulta)
            self.assertEqual(servicos.citacoes_da_consulta(consulta),
                             [("Hipóteses", reverse("estudos:nota", args=[nota.pk]))])

    def test_duas_sessoes_no_mesmo_dia_pedem_a_hora(self):
        manha = self.sessao(self.marcos, dias_atras=2, hora=9)
        self.sessao(self.marcos, dias_atras=2, hora=15)
        dia = timezone.localtime(manha.inicio)
        nota = self.nota("X", f"[[Sessão {dia:%d/%m/%Y}]] e [[Sessão {dia:%d/%m/%Y} 09:00]]")
        with self.como_ana():
            saida = servicos.ligacoes_de_saida(nota)
            self.assertTrue(saida[0].ambigua)
            self.assertEqual(saida[1].consulta, manha)

    def test_sessao_de_outro_paciente_nao_resolve(self):
        da_lia = self.sessao(self.lia, dias_atras=4)
        nota = self.nota("X", f"[[Sessão {timezone.localtime(da_lia.inicio):%d/%m/%Y}]]")
        with self.como_ana():
            self.assertTrue(servicos.ligacoes_de_saida(nota)[0].por_criar)


class Casal(Base):
    def test_liga_a_nota_de_quem_divide_o_caso_e_nao_de_outro_paciente(self):
        self.nota("Rotina do casal", paciente=self.lia)
        nota = self.nota("Visão do Marcos", "[[Rotina do casal]]")
        with self.como_ana():
            self.assertTrue(servicos.ligacoes_de_saida(nota)[0].por_criar)      # ainda não dividem caso
            criar_caso_coletivo([self.marcos, self.lia])
            servicos.reindexar(nota)
            destino = servicos.ligacoes_de_saida(nota)[0].nota
            self.assertEqual(destino.paciente, self.lia)
            sugeridas = [(s["rotulo"], s["pessoa"]) for s in servicos.sugestoes(self.marcos, "rotina")]
            self.assertIn(("Rotina do casal", "Lia Estudo"), sugeridas)
            # Busca e etiquetas continuam por pessoa.
            self.assertEqual(servicos.buscar(self.marcos, "Rotina do casal")[0].nota, nota)
            self.assertEqual(len(servicos.buscar(self.marcos, "Rotina")), 1)


class Padroes(Base):
    def test_etiquetas_com_contagem_e_linha_do_tempo(self):
        consulta = self.sessao(self.marcos, dias_atras=10)
        dia = timezone.localtime(consulta.inicio)
        self.nota("A", f"#Luto na [[Sessão {dia:%d/%m/%Y}]]")
        self.nota("B", "#luto e #trabalho")
        arquivada = self.nota("C", "#luto")
        with self.como_ana():
            servicos.arquivar(arquivada)
            etiquetas = servicos.etiquetas_do_paciente(self.marcos, "frequencia")
            self.assertEqual([(e.como_escrita, e.quantidade) for e in etiquetas], [("Luto", 2), ("trabalho", 1)])
            marcos = servicos.linha_do_tempo(self.marcos, "LUTO")
            self.assertEqual([(m.nota.titulo, m.pela_sessao) for m in marcos], [("A", True), ("B", False)])
            self.assertEqual(marcos[0].data, dia.date())


class Isolamento(Base):
    def test_telas_de_outro_psicologo_dao_404(self):
        self.entrar(self.ana)
        for rota in (reverse("estudos:caderno", args=[self.carla.pk]),
                     reverse("estudos:nota", args=[self.nota_da_carla.pk]),
                     reverse("estudos:editar", args=[self.nota_da_carla.pk]),
                     reverse("estudos:sugestoes", args=[self.carla.pk]),
                     reverse("estudos:exportar", args=[self.carla.pk])):
            self.assertEqual(self.client.get(rota).status_code, 404, rota)
        self.assertEqual(self.client.post(reverse("estudos:arquivar", args=[self.nota_da_carla.pk])).status_code, 404)
        self.assertIsNone(self.recarregar(self.nota_da_carla).arquivada_em)

    def test_titulo_de_outro_psicologo_nao_resolve_nem_aparece(self):
        nota = self.nota("X", "[[Segredo do Bruno]] #luto")
        with self.como_ana():
            self.assertTrue(servicos.ligacoes_de_saida(nota)[0].por_criar)
            self.assertEqual(servicos.sugestoes(self.marcos, "segredo"), [])
            self.assertEqual([e.quantidade for e in servicos.etiquetas_do_paciente(self.marcos)], [1])

    def test_rls_nao_entrega_nota_de_outro_psicologo_nem_por_sql_cru(self):
        if connection.vendor != "postgresql":
            self.skipTest("RLS exige PostgreSQL.")
        self.nota("Da Ana", "[[Mãe]] #tema")
        with transaction.atomic():
            db.assumir_papel_da_aplicacao()
            db.aplicar_escopo(self.ana.pk)
            with connection.cursor() as cursor:
                cursor.execute("SELECT titulo FROM estudos_notadeestudo")
                self.assertEqual(cursor.fetchall(), [("Da Ana",)])
                cursor.execute("SELECT count(*) FROM estudos_etiquetadanota")
                self.assertEqual(cursor.fetchone()[0], 1)
                cursor.execute("SELECT alvo FROM estudos_ligacao")
                self.assertEqual(cursor.fetchall(), [("Mãe",)])

    def test_ligacao_nao_aponta_para_registro_de_outro_psicologo(self):
        nota = self.nota("X")
        with self.como_ana(), self.assertRaises(ValidationError):
            Ligacao(origem=nota, posicao=0, alvo="y", destino_nota=self.nota_da_carla).save()


class Guarda(Base):
    def test_paciente_com_nota_nao_e_excluido_de_vez(self):
        with self.como_ana():
            self.assertIsNone(motivo_para_nao_excluir(self.lia))
        self.nota("Qualquer", paciente=self.lia)
        with self.como_ana():
            self.assertIn("estudo de caso", motivo_para_nao_excluir(self.lia))

    def test_criar_alterar_e_ver_entram_na_trilha_sem_o_texto(self):
        nota = self.nota("Mãe", "conteúdo sensível")
        self.entrar(self.ana)
        self.client.get(reverse("estudos:nota", args=[nota.pk]))
        with self.como_ana():
            acoes = list(RegistroAuditoria.objects.filter(alvo="estudos.notadeestudo", alvo_id=nota.pk)
                         .values_list("acao", "titular_id"))
            self.assertIn((RegistroAuditoria.Acao.CRIAR, self.marcos.pk), acoes)
            self.assertIn((RegistroAuditoria.Acao.VER, self.marcos.pk), acoes)
            self.assertNotIn("conteúdo sensível", str(list(RegistroAuditoria.objects.values_list("campos", flat=True))))


class Telas(Base):
    def test_criar_pela_tela_e_ver_a_nota_desenhada_sem_html_injetado(self):
        self.entrar(self.ana)
        resposta = self.client.post(reverse("estudos:nova", args=[self.marcos.pk]),
                                    {"titulo": "Hipóteses", "texto": "<script>x</script> [[Mãe]] #luto"})
        with self.como_ana():
            nota = NotaDeEstudo.objects.get(titulo="Hipóteses")
        self.assertRedirects(resposta, reverse("estudos:nota", args=[nota.pk]))
        pagina = self.client.get(reverse("estudos:nota", args=[nota.pk]))
        self.assertNotContains(pagina, "<script>x</script>")
        self.assertContains(pagina, "ligacao-por-criar")
        self.assertContains(pagina, "Só você vê")
        self.assertContains(self.client.get(reverse("estudos:caderno", args=[self.marcos.pk])), "#luto")

    def test_titulo_repetido_volta_com_erro_no_formulario(self):
        self.nota("Mãe")
        self.entrar(self.ana)
        resposta = self.client.post(reverse("estudos:nova", args=[self.marcos.pk]), {"titulo": "MÃE", "texto": ""})
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Já existe uma nota com este título")

    def test_salvar_volta_para_a_origem(self):
        self.entrar(self.ana)
        caderno = reverse("estudos:caderno", args=[self.marcos.pk])
        resposta = self.client.post(reverse("estudos:nova", args=[self.marcos.pk]),
                                    {"titulo": "A", "texto": "", "origem": caderno})
        self.assertRedirects(resposta, caderno)

    def test_aba_na_ficha_e_citacao_na_tela_da_sessao(self):
        consulta = self.sessao(self.marcos, dias_atras=5)
        self.nota("Hipóteses", f"[[Sessão {timezone.localtime(consulta.inicio):%d/%m/%Y}]]")
        self.entrar(self.ana)
        self.assertContains(self.client.get(reverse("pacientes:detalhe", args=[self.marcos.pk])), "Estudo de caso")
        self.assertContains(self.client.get(reverse("atendimentos:editar", args=[consulta.pk])),
                            "Citada em 1 nota de estudo")

    def test_sugestoes_trazem_notas_e_sessoes(self):
        self.nota("Relação com a mãe")
        self.sessao(self.marcos, dias_atras=6)
        self.entrar(self.ana)
        itens = self.client.get(reverse("estudos:sugestoes", args=[self.marcos.pk]), {"q": ""}).json()["itens"]
        self.assertEqual({i["tipo"] for i in itens}, {"nota", "sessao"})

    def test_exportar_zip_com_arquivadas_a_parte_e_na_trilha(self):
        self.nota("Mãe", "[[Pai]]")
        arquivada = self.nota("Antiga")
        with self.como_ana():
            servicos.arquivar(arquivada)
        self.entrar(self.ana)
        resposta = self.client.get(reverse("estudos:exportar", args=[self.marcos.pk]))
        self.assertEqual(resposta["Content-Type"], "application/zip")
        nomes = set(zipfile.ZipFile(io.BytesIO(resposta.content)).namelist())
        self.assertEqual(nomes, {"LEIA-ME.md", "Mãe.md", "Arquivadas/Antiga.md"})
        with self.como_ana():
            self.assertEqual(RegistroAuditoria.objects.filter(acao=RegistroAuditoria.Acao.EXPORTAR).count(), 2)
