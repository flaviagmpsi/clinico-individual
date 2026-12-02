"""O vigia (fatia 4): CNES por município, fontes que mudam, calendário, a rota do agendador e o quadro da cidade."""

import struct
from datetime import date, timedelta
from unittest import mock

from django.db import connection, transaction
from django.db.utils import ProgrammingError
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from consultor import cnes, curadoria, rede_local, vigia
from consultor.models import Documento, ImportacaoDoCnes, Municipio, ServicoDaRede
from contas.models import Psicologo
from core import db

SENHA = "Senha-de-teste-123!"


def dbf(registros: list[dict]) -> bytes:
    """Um DBF mínimo, como o que sai do `.dbc` do DATASUS, para o teste não depender do FTP."""
    campos = [("CNES", 7), ("CODUFMUN", 6), ("SGRUPHAB", 4), ("CMPT_FIM", 6)]
    tamanho_do_registro = 1 + sum(t for _, t in campos)
    cabecalho = bytearray(32)
    cabecalho[0] = 3
    struct.pack_into("<IHH", cabecalho, 4, len(registros), 32 + 32 * len(campos) + 1, tamanho_do_registro)
    corpo = bytearray(cabecalho)
    for nome, tamanho in campos:
        campo = bytearray(32)
        campo[:len(nome)] = nome.encode()
        campo[11] = ord("C")
        campo[16] = tamanho
        corpo += campo
    corpo += b"\r"
    for registro in registros:
        corpo += b" " + b"".join(str(registro.get(n, "")).ljust(t)[:t].encode("latin-1") for n, t in campos)
    return bytes(corpo + b"\x1a")


class FonteFalsa(cnes.FonteDoCnes):
    def __init__(self, competencia="202610", por_uf=None, falha_em=None):
        self.competencia, self.por_uf, self.falha_em = competencia, por_uf or {}, falha_em

    def ultima_competencia(self):
        return self.competencia

    def habilitacoes(self, uf, competencia):
        if uf == self.falha_em:
            raise OSError("FTP fora do ar")
        return dbf(self.por_uf.get(uf, []))

    def municipios(self):
        return [{"municipio-id": 3106200, "municipio-nome": "Belo Horizonte", "UF-sigla": "MG"},
                {"municipio-id": 3118601, "municipio-nome": "Contagem", "UF-sigla": "MG"},
                {"municipio-id": 5208707, "municipio-nome": "Goiânia", "UF-sigla": "GO"},
                {"municipio-id": 5208905, "municipio-nome": "Goiás", "UF-sigla": "GO"},
                {"municipio-id": 2903201, "municipio-nome": "Bom Jesus da Lapa", "UF-sigla": "BA"},
                {"municipio-id": 2201606, "municipio-nome": "Bom Jesus", "UF-sigla": "PI"},
                {"municipio-id": 4302402, "municipio-nome": "Bom Jesus", "UF-sigla": "RS"}]


MG = [{"CNES": "0022691", "CODUFMUN": "310620", "SGRUPHAB": "0618", "CMPT_FIM": "999999"},
      {"CNES": "0027626", "CODUFMUN": "310620", "SGRUPHAB": "0635", "CMPT_FIM": "999999"},
      {"CNES": "0027627", "CODUFMUN": "310620", "SGRUPHAB": "0635", "CMPT_FIM": "999999"},
      {"CNES": "1111111", "CODUFMUN": "310620", "SGRUPHAB": "0615", "CMPT_FIM": "999999"},   # 0615 não é CAPS
      {"CNES": "2222222", "CODUFMUN": "311860", "SGRUPHAB": "0616", "CMPT_FIM": "202501"}]   # habilitação vencida


class Arquivo(SimpleTestCase):
    def test_le_o_dbf_e_fica_so_com_caps_em_vigor(self):
        achados = cnes.caps_habilitados(cnes.ler_dbf(dbf(MG)), "202610")
        self.assertEqual(achados, [(310620, "0022691", "CAPS_III"), (310620, "0027626", "CAPS_AD_III"),
                                   (310620, "0027627", "CAPS_AD_III")])


class Importacao(TransactionTestCase):
    def test_importa_aos_poucos_e_so_vale_quando_completa(self):
        fonte = FonteFalsa(por_uf={"MG": MG})
        with curadoria.como_curadoria():
            cnes.importar_municipios(fonte)
            primeira = cnes.avancar_importacao(fonte, estados_por_vez=5)
        self.assertIn("5 de 27", primeira)
        self.assertIsNone(cnes.competencia_vigente())
        with curadoria.como_curadoria():
            for _ in range(6):
                cnes.avancar_importacao(fonte, estados_por_vez=5)
        self.assertEqual(cnes.competencia_vigente(), "202610")
        bh = Municipio.objects.get(codigo=310620)
        self.assertEqual(dict(cnes.caps_no_municipio(bh, "202610")), {"CAPS_III": 1, "CAPS_AD_III": 2})

    def test_estado_que_falha_e_tentado_de_novo(self):
        with curadoria.como_curadoria():
            recado = cnes.avancar_importacao(FonteFalsa(falha_em="AC"))
        self.assertIn("parou em AC", recado)
        self.assertEqual(ImportacaoDoCnes.objects.get().ufs_feitas, [])

    def test_competencia_nova_troca_a_antiga_so_no_fim(self):
        with curadoria.como_curadoria():
            cnes.importar_municipios(FonteFalsa())
            cnes.avancar_importacao(FonteFalsa(competencia="202609", por_uf={"MG": MG}), estados_por_vez=27)
            cnes.avancar_importacao(FonteFalsa(competencia="202610", por_uf={"MG": MG[:1]}), estados_por_vez=10)
        self.assertEqual(cnes.competencia_vigente(), "202609")
        self.assertTrue(ServicoDaRede.objects.filter(competencia="202609").exists())
        with curadoria.como_curadoria():
            cnes.avancar_importacao(FonteFalsa(competencia="202610", por_uf={"MG": MG[:1]}), estados_por_vez=27)
        self.assertEqual(cnes.competencia_vigente(), "202610")
        self.assertFalse(ServicoDaRede.objects.filter(competencia="202609").exists())


def guardar(citacao, url="https://exemplo.gov.br/norma", **extra):
    with curadoria.como_curadoria():
        documento, _ = curadoria.guardar_norma(citacao=citacao, titulo=citacao, texto="Art. 1º Texto.",
                                               area=Documento.Area.ETICA, autoridade="X", fonte_url=url,
                                               publicar_ja=True)
        for campo, valor in extra.items():
            setattr(documento, campo, valor)
        documento.save()
    return documento


class Fontes(TransactionTestCase):
    def test_primeira_igual_e_mudou(self):
        documento = guardar("Lei A")
        pagina = [b"<html><script>var x=1</script><p>Art. 1</p></html>"]
        baixador = lambda url: (pagina[0], "text/html")   # noqa: E731
        with curadoria.como_curadoria():
            self.assertEqual(vigia.conferir_fonte(documento, baixador=baixador), "primeira")
            pagina[0] = b"<html><script>var x=2</script><p>Art. 1</p></html>"   # só o script mudou
            self.assertEqual(vigia.conferir_fonte(documento, baixador=baixador), "igual")
            pagina[0] = b"<html><p>Art. 1 com texto novo</p></html>"
            self.assertEqual(vigia.conferir_fonte(documento, baixador=baixador), "mudou")
        documento.refresh_from_db()
        self.assertTrue(documento.em_revisao)
        self.assertIn(documento, list(vigia.fila_a_revisar()))

    def test_fonte_fora_do_ar_nao_e_mudanca(self):
        documento = guardar("Lei B")

        def falha(url):
            raise OSError("recusou")
        with curadoria.como_curadoria():
            self.assertEqual(vigia.conferir_fonte(documento, baixador=falha), "erro")
        documento.refresh_from_db()
        self.assertFalse(documento.em_revisao)
        self.assertEqual(documento.fonte_erro, "recusou")

    def test_calendario_vencido_liga_o_selo(self):
        documento = guardar("Trilha C", revisar_ate=date.today() - timedelta(days=1))
        with curadoria.como_curadoria():
            self.assertEqual(vigia.ronda_do_calendario(), 1)
        documento.refresh_from_db()
        self.assertTrue(documento.em_revisao)

    def test_conferido_tira_o_selo(self):
        documento = guardar("Lei D", em_revisao=True, fonte_mudou_em=timezone.now())
        with curadoria.como_curadoria():
            vigia.conferido_sem_mudanca(documento)
        documento.refresh_from_db()
        self.assertFalse(documento.em_revisao)


@override_settings(CONSULTOR_CRON_SEGREDO="segredo-do-vigia")
class Rota(TransactionTestCase):
    def test_sem_segredo_e_403(self):
        self.assertEqual(self.client.post(reverse("consultor:vigiar")).status_code, 403)
        self.assertEqual(self.client.post(reverse("consultor:vigiar"), HTTP_X_CRON_SEGREDO="errado").status_code,
                         403)

    def test_com_segredo_roda_as_rondas(self):
        guardar("Lei E")
        with mock.patch("consultor.cnes.FonteDoCnes", lambda: FonteFalsa(por_uf={"MG": MG})), \
                mock.patch("consultor.vigia.baixar", lambda url: (b"<p>x</p>", "text/html")):
            resposta = self.client.post(reverse("consultor:vigiar"), HTTP_X_CRON_SEGREDO="segredo-do-vigia")
        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        self.assertTrue(dados["ok"])
        self.assertEqual(dados["fontes"], {"primeira": 1})
        self.assertTrue(Municipio.objects.exists())


class QuadroDaCidade(TransactionTestCase):
    def setUp(self):
        with curadoria.como_curadoria():
            cnes.importar_municipios(FonteFalsa())
            cnes.avancar_importacao(FonteFalsa(por_uf={"MG": MG}), estados_por_vez=27)

    def test_cidade_com_caps(self):
        quadro = rede_local.montar("Existe CAPS AD em Belo Horizonte?")
        self.assertEqual(quadro["cidade"], "Belo Horizonte (MG)")
        self.assertEqual(quadro["competencia"], "10/2026")
        self.assertEqual(quadro["tem"], [{"tipo": "CAPS III", "quantos": 1}, {"tipo": "CAPS AD III", "quantos": 2}])
        self.assertEqual(quadro["pedido"], "CAPS AD")
        self.assertFalse(quadro["falta_o_pedido"])   # o AD III conta como CAPS AD
        self.assertTrue(rede_local.montar("Existe CAPS i em Belo Horizonte?")["falta_o_pedido"])

    def test_caps_i_minusculo_e_infantojuvenil_e_maiusculo_e_tipo_i(self):
        self.assertEqual(rede_local.tipo_pedido("Tem CAPS i em Contagem?"), ServicoDaRede.Tipo.CAPS_I_INFANTIL)
        self.assertEqual(rede_local.tipo_pedido("Tem CAPS I em Contagem?"), ServicoDaRede.Tipo.CAPS_I)

    def test_cidade_sem_caps(self):
        quadro = rede_local.montar("Contagem tem CAPS?")
        self.assertEqual(quadro["tem"], [])

    def test_nome_repetido_pede_o_estado(self):
        self.assertEqual(rede_local.montar("Tem CAPS em Bom Jesus?")["situacao"], "ambigua")
        self.assertEqual(rede_local.montar("Tem CAPS em Bom Jesus, RS?")["cidade"], "Bom Jesus (RS)")

    def test_nome_mais_longo_vence_e_estado_nao_vira_cidade(self):
        self.assertEqual(rede_local.montar("Tem CAPS em Bom Jesus da Lapa?")["cidade"], "Bom Jesus da Lapa (BA)")
        self.assertEqual(rede_local.montar("Tem CAPS em Goiânia, Goiás?")["cidade"], "Goiânia (GO)")

    def test_sem_falar_de_caps_nao_monta_nada(self):
        self.assertEqual(rede_local.montar("Atendo em Belo Horizonte, preciso de alvará?"), {})


class TravaDoBanco(TransactionTestCase):
    """Todo mundo lê a lista de CAPS; só a curadoria (o vigia) escreve nela."""

    def setUp(self):
        if connection.vendor != "postgresql":
            self.skipTest("RLS é do PostgreSQL.")
        with curadoria.como_curadoria():
            cnes.importar_municipios(FonteFalsa())

    def _como_aplicacao(self, sql):
        with transaction.atomic():
            db.assumir_papel_da_aplicacao()
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('hamilton.administradora', 'nao', true)")
                cursor.execute(sql)
                return cursor.fetchall() if cursor.description else cursor.rowcount

    def test_le_mas_nao_escreve(self):
        self.assertEqual(self._como_aplicacao("SELECT count(*) FROM consultor_municipio")[0][0], 7)
        self.assertEqual(self._como_aplicacao("UPDATE consultor_municipio SET nome = 'x'"), 0)
        with self.assertRaises(ProgrammingError):
            self._como_aplicacao("INSERT INTO consultor_servicodarede (competencia, municipio_id, cnes, tipo) "
                                 "VALUES ('202610', 310620, '9999999', 'CAPS_I')")


class FilaNaCuradoria(TransactionTestCase):
    def test_fila_aparece_e_conferido_tira(self):
        chefe = Psicologo.objects.create_user(email="chefe.vigia@t.com", password=SENHA, nome_completo="Chefe",
                                              crp_regiao="04", crp_numero="7401", is_staff=True, is_superuser=True)
        Psicologo.objects.filter(pk=chefe.pk).update(quiz_concluido_em=timezone.now())
        self.assertTrue(self.client.login(username=chefe.email, password=SENHA))
        documento = guardar("Lei F", em_revisao=True, fonte_mudou_em=timezone.now())
        pagina = self.client.get(reverse("consultor:acervo"))
        self.assertContains(pagina, "A página oficial mudou em")
        self.client.post(reverse("consultor:acao", args=[documento.pk]), {"acao": "conferido"})
        documento.refresh_from_db()
        self.assertFalse(documento.em_revisao)
