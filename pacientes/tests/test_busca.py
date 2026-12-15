"""A busca da lista de pacientes (Etapa 6 da rodada de UX de 2026-12-14): sem acento, CPF e telefone com ou sem
pontuação, nome social, e o vazio com saídas. Nomes e documentos fictícios."""

from django.test import TransactionTestCase
from django.urls import reverse

from contas.models import Psicologo
from core import contexto
from pacientes import busca
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "senha-de-teste-123"


class BuscaDePacientes(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(
            email="ana.busca@exemplo.com", password=SENHA, nome_completo="Ana Busca", cpf="11111111111",
            telefone="31988887777", crp_regiao="04", crp_numero="818181")
        with contexto.como(self.ana.pk):
            cadastrar_paciente(Paciente(nome="João Conceição", cpf="52998224725", telefone="31987654321"))
            cadastrar_paciente(Paciente(nome="Maria Souza", nome_social="Tainá", email="MARIA@exemplo.com"))

    def nomes(self, termo):
        with contexto.como(self.ana.pk):
            return sorted(p.nome for p in busca.buscar(Paciente.objects.all(), termo))

    def test_acento_e_maiuscula_nao_importam(self):
        self.assertEqual(self.nomes("joao conceicao"), ["João Conceição"])
        self.assertEqual(self.nomes("CONCEIÇÃO"), ["João Conceição"])
        self.assertEqual(self.nomes("taina"), ["Maria Souza"])          # nome social
        self.assertEqual(self.nomes("maria@exemplo"), ["Maria Souza"])  # e-mail

    def test_cpf_e_telefone_com_ou_sem_pontuacao(self):
        self.assertEqual(self.nomes("529.982.247-25"), ["João Conceição"])
        self.assertEqual(self.nomes("52998224725"), ["João Conceição"])
        self.assertEqual(self.nomes("98765-4321"), ["João Conceição"])

    def test_vazio_mostra_saidas_e_a_url_guarda_a_busca(self):
        self.client.login(username=self.ana.email, password=SENHA)
        resposta = self.client.get(reverse("pacientes:lista"), {"q": "ninguém"})
        self.assertContains(resposta, "Nenhum paciente encontrado")
        self.assertContains(resposta, "Limpar busca")
        self.assertContains(resposta, "Procurar nos encerrados")
        self.assertContains(resposta, "q=ningu%C3%A9m")
        self.assertContains(resposta, "Cadastrar novo paciente")
        self.assertContains(resposta, 'data-busca-ao-digitar="#resultado-da-busca"')
