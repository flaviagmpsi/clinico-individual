"""A curadoria é tela da equipe: a psicóloga nem sabe que existe (404)."""

from django.urls import reverse
from django.utils import timezone

from consultor.models import Documento
from consultor.tests import ComAssuntos
from contas.models import Psicologo

SENHA = "Senha-de-teste-123!"


def criar(email, crp, **extra):
    pessoa = Psicologo.objects.create_user(
        email=email, password=SENHA, nome_completo=f"Pessoa {crp}", crp_regiao="04", crp_numero=crp, **extra)
    Psicologo.objects.filter(pk=pessoa.pk).update(quiz_concluido_em=timezone.now())
    return pessoa


class Porta(ComAssuntos):
    def test_psicologa_comum_recebe_404(self):
        ana = criar("ana.consultor@t.com", "7101")
        self.assertTrue(self.client.login(username=ana.email, password=SENHA))
        for rota in ["consultor:acervo", "consultor:novo", "consultor:buscar"]:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(reverse(rota)).status_code, 404)

    def test_anonimo_vai_para_o_login(self):
        resposta = self.client.get(reverse("consultor:acervo"))
        self.assertEqual(resposta.status_code, 302)

    def test_so_a_curadoria_ve_o_botao_construir(self):
        ana = criar("ana.botao@t.com", "7103")
        flavia = criar("flavia.botao@t.com", "7104", curadora_do_consultor=True)
        for pessoa, ve in [(ana, False), (flavia, True)]:
            with self.subTest(pessoa=pessoa.email):
                self.assertTrue(self.client.login(username=pessoa.email, password=SENHA))
                resposta = self.client.get(reverse("consultor:inicio"))
                (self.assertContains if ve else self.assertNotContains)(resposta, "Construir o Consultor")


class CuradoraSemSerSuperusuaria(ComAssuntos):
    """ADR-164: a conta do dia a dia, marcada como curadora, cura o acervo pela tela — e o banco deixa gravar."""

    def test_entra_cria_e_publica(self):
        flavia = criar("flavia.curadora@t.com", "7105", curadora_do_consultor=True)
        self.assertTrue(self.client.login(username=flavia.email, password=SENHA))
        for rota in ["consultor:acervo", "consultor:assuntos", "consultor:orientacoes", "consultor:conversar"]:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(reverse(rota)).status_code, 200)
        self.client.post(reverse("consultor:novo"), {
            "titulo": "Código de Ética Profissional do Psicólogo", "citacao": "Código de Ética", "tipo": "NORMA",
            "area": "ETICA", "autoridade": "CFP", "licenca": "ATO_OFICIAL", "fonte_url": "",
            "publicado_na_fonte_em": "", "revisar_ate": "", "observacao": "",
            "texto": "Art. 1º São deveres.\nArt. 9º É dever respeitar o sigilo."})
        documento = Documento.objects.get()
        self.client.post(reverse("consultor:acao", args=[documento.pk]), {"acao": "publicar"})
        documento.refresh_from_db()
        self.assertTrue(documento.publicado)
        self.assertEqual(documento.publicado_por, flavia)


class Curadora(ComAssuntos):
    def setUp(self):
        self.chefe = criar("chefe.consultor@t.com", "7102", is_staff=True, is_superuser=True)
        self.assertTrue(self.client.login(username=self.chefe.email, password=SENHA))

    def criar_documento(self, **campos):
        dados = {"titulo": "Código de Ética Profissional do Psicólogo", "citacao": "Código de Ética",
                 "tipo": "NORMA", "area": "ETICA", "autoridade": "CFP", "licenca": "ATO_OFICIAL",
                 "fonte_url": "", "publicado_na_fonte_em": "", "revisar_ate": "", "observacao": "",
                 "texto": "Art. 1º São deveres.\nArt. 9º É dever respeitar o sigilo."}
        dados.update(campos)
        return self.client.post(reverse("consultor:novo"), dados)

    def test_cria_rascunho_cortado_por_artigo(self):
        resposta = self.criar_documento()
        documento = Documento.objects.get()
        self.assertRedirects(resposta, reverse("consultor:documento", args=[documento.pk]))
        self.assertFalse(documento.publicado)
        self.assertEqual([t.citacao for t in documento.trechos.all()],
                         ["Código de Ética, Art. 1º", "Código de Ética, Art. 9º"])

    def test_publica_e_a_busca_acha(self):
        self.criar_documento()
        documento = Documento.objects.get()
        self.client.post(reverse("consultor:acao", args=[documento.pk]), {"acao": "publicar"})
        documento.refresh_from_db()
        self.assertTrue(documento.publicado)
        self.assertEqual(documento.publicado_por, self.chefe)
        resposta = self.client.get(reverse("consultor:buscar"), {"q": "sigilo"})
        self.assertContains(resposta, "Código de Ética, Art. 9º")

    def test_livro_com_texto_e_recusado_no_formulario(self):
        resposta = self.criar_documento(citacao="Livro", tipo="MATERIAL", licenca="SO_FICHA")
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "entra só como ficha")
        self.assertFalse(Documento.objects.exists())

    def test_revogar_mantem_no_acervo(self):
        self.criar_documento()
        documento = Documento.objects.get()
        self.client.post(reverse("consultor:acao", args=[documento.pk]),
                         {"acao": "revogar", "revogado_em": "2024-01-01"})
        documento.refresh_from_db()
        self.assertTrue(documento.revogado)
        self.assertContains(self.client.get(reverse("consultor:acervo")), "Revogado em 01/01/2024")
