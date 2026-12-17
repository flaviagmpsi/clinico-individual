"""O começo do registro no celular (ADR-167): o botão grande de gravar, os atalhos e o "Ver o último registro".

O botão só aparece com a IA ligada e com a sessão ainda sem registro salvo; o que é de celular ou de computador é
CSS (`d-md-none`), então aqui se confere o HTML que cada caso recebe. Pacientes e textos são fictícios.
"""

from unittest import mock

from atendimentos import servicos as agenda
from core import contexto
from prontuarios import servicos
from prontuarios.tests.test_telas import REALIZADA, BaseTelasProntuario, momento

BOTAO_GRANDE = 'class="gravar-grande"'
PREFIRO_ESCREVER = 'href="#formulario" data-escrever'


class ComecoDoRegistroNoCelular(BaseTelasProntuario):
    def ligar_ia(self):
        self.ana.usa_ia_no_prontuario = True
        self.ana.save(update_fields=["usa_ia_no_prontuario"])

    @mock.patch("prontuarios.ia.disponivel", return_value=True)
    def test_com_ia_ligada_e_sem_registro_abre_no_botao_de_gravar(self, _):
        self.ligar_ia()
        self.entrar(self.ana)
        resposta = self.client.get(self.escrever())
        self.assertContains(resposta, BOTAO_GRANDE)
        self.assertContains(resposta, "Gravar o relato")
        self.assertContains(resposta, "Prefiro escrever")
        self.assertContains(resposta, "Como escrever o registro")

    @mock.patch("prontuarios.ia.disponivel", return_value=True)
    def test_com_registro_salvo_abre_no_registro_sem_o_botao(self, _):
        self.ligar_ia()
        with contexto.como(self.ana.pk):
            servicos.confirmar(self.sessao, self.marcos, texto="Registro fictício de teste.")
        self.entrar(self.ana)
        resposta = self.client.get(self.escrever())
        self.assertNotContains(resposta, BOTAO_GRANDE)
        self.assertNotContains(resposta, PREFIRO_ESCREVER)

    @mock.patch("prontuarios.ia.disponivel", return_value=True)
    def test_com_ia_desligada_fica_o_convite_e_o_prefiro_escrever(self, _):
        self.entrar(self.ana)
        resposta = self.client.get(self.escrever())
        self.assertNotContains(resposta, BOTAO_GRANDE)
        self.assertContains(resposta, "Ligar a escrita assistida")
        self.assertContains(resposta, "Prefiro escrever")

    @mock.patch("prontuarios.ia.disponivel", return_value=True)
    def test_ver_o_ultimo_registro_leva_a_sessao_anterior_com_registro(self, _):
        self.ligar_ia()
        with contexto.como(self.ana.pk):
            servicos.confirmar(self.sessao, self.marcos, texto="Registro fictício de teste.")
            seguinte = agenda.cadastrar_avulsa(self.sessao.caso, estado=REALIZADA, inicio=momento(10))
        self.entrar(self.ana)
        resposta = self.client.get(self.escrever(consulta=seguinte))
        self.assertContains(resposta, "Ver o último registro")
        self.assertContains(resposta, self.escrever())

    @mock.patch("prontuarios.ia.disponivel", return_value=True)
    def test_sem_registro_anterior_nao_ha_o_atalho(self, _):
        self.ligar_ia()
        self.entrar(self.ana)
        self.assertNotContains(self.client.get(self.escrever()), "Ver o último registro")

