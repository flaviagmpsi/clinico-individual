"""O rascunho que a tela guarda sozinha (Etapa 6 da rodada de UX de 2026-12-14).

Fica no servidor, com dono e RLS; volta à tela quando ela é reaberta; some ao salvar e ao cancelar a edição; não vira
versão do prontuário; e texto igual ao salvo não é guardado. Nomes fictícios.
"""

import json
from datetime import timedelta

from django.db import connection, transaction
from django.urls import reverse
from django.utils import timezone

from core import contexto, db
from core.models import RegistroAuditoria
from prontuarios import anamneses, rascunho_automatico, servicos
from prontuarios.models import RascunhoAutomatico, VersaoProntuario
from prontuarios.tests.test_telas import BaseTelasProntuario


class RascunhoDoRegistro(BaseTelasProntuario):
    def url(self, consulta=None, paciente=None):
        return reverse("prontuarios:rascunho", args=[(consulta or self.sessao).pk, (paciente or self.marcos).pk])

    def test_guarda_no_servidor_e_devolve_a_hora(self):
        self.entrar(self.ana)
        resposta = self.client.post(self.url(), {"texto": "Começo do registro."})
        dados = json.loads(resposta.content)
        self.assertTrue(dados["guardado"])
        self.assertRegex(dados["hora"], r"^\d\d:\d\d$")
        rascunho = RascunhoAutomatico.objetos_todos.get()
        self.assertEqual(rascunho.psicologo_id, self.ana.pk)
        self.assertEqual(rascunho.textos, {"texto": "Começo do registro."})
        self.assertFalse(VersaoProntuario.objetos_todos.exists())   # não vira versão do prontuário

    def test_a_tela_reaberta_traz_o_texto_de_volta(self):
        self.entrar(self.ana)
        self.client.post(self.url(), {"texto": "Texto que ficou pela metade."})
        tela = self.client.get(self.escrever())
        self.assertContains(tela, "Texto que ficou pela metade.")
        self.assertContains(tela, "Recuperei o que você estava escrevendo")
        self.assertContains(tela, "data-recuperado")

    def test_texto_igual_ao_salvo_nao_e_guardado(self):
        with contexto.como(self.ana.pk):
            servicos.confirmar(self.sessao, self.marcos, texto="Registro salvo.")
        self.entrar(self.ana)
        dados = json.loads(self.client.post(self.url(), {"texto": "Registro salvo.  "}).content)
        self.assertFalse(dados["guardado"])
        self.assertFalse(RascunhoAutomatico.objetos_todos.exists())

    def test_salvar_apaga_o_rascunho_automatico(self):
        self.entrar(self.ana)
        self.client.post(self.url(), {"texto": "Rascunho."})
        self.client.post(self.escrever(), {"texto": "Rascunho.", "acao": "confirmar"})
        self.assertFalse(RascunhoAutomatico.objetos_todos.exists())
        self.assertNotContains(self.client.get(self.escrever()), "Recuperei")

    def test_cancelar_edicao_apaga_e_volta_para_a_tela(self):
        self.entrar(self.ana)
        self.client.post(self.url(), {"texto": "Vou desistir disto."})
        resposta = self.client.post(self.url(), {"acao": "cancelar", "texto": "Vou desistir disto."})
        self.assertRedirects(resposta, self.escrever(), fetch_redirect_response=False)
        self.assertFalse(RascunhoAutomatico.objetos_todos.exists())

    def test_outra_conta_nao_alcanca(self):
        self.entrar(self.bruno)
        self.assertEqual(self.client.post(self.url(), {"texto": "x"}).status_code, 404)
        self.entrar(self.ana)
        self.client.post(self.url(), {"texto": "Só da Ana."})
        with contexto.como(self.bruno.pk):
            self.assertFalse(RascunhoAutomatico.objects.exists())
        with transaction.atomic():   # nem por SQL cru: a policy de RLS barra no banco
            db.assumir_papel_da_aplicacao()
            db.aplicar_escopo(self.bruno.pk)
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM prontuarios_rascunhoautomatico")
                self.assertEqual(cursor.fetchone()[0], 0)

    def test_a_trilha_registra_o_comeco_e_nao_cada_gravacao(self):
        self.entrar(self.ana)
        for texto in ("a", "ab", "abc"):
            self.client.post(self.url(), {"texto": texto})
        trilha = RegistroAuditoria.objetos_todos.filter(alvo="prontuarios.rascunhoautomatico")
        self.assertEqual(list(trilha.values_list("acao", flat=True)), [RegistroAuditoria.Acao.CRIAR])

    def test_esquecido_some_em_30_dias(self):
        with contexto.como(self.ana.pk):
            velho = rascunho_automatico.guardar(self.marcos, self.sessao, {"texto": "antigo"})
            RascunhoAutomatico.objects.filter(pk=velho.pk).update(atualizado_em=timezone.now() - timedelta(days=31))
            rascunho_automatico.guardar(self.marcos, None, {"tema_1": "novo"})
            self.assertEqual(list(RascunhoAutomatico.objects.values_list("consulta", flat=True)), [None])


class RascunhoDaAnamnese(BaseTelasProntuario):
    def tema(self):
        with contexto.como(self.ana.pk):
            return next(t for t in anamneses.roteiro() if t.origem == "queixa_principal")

    def test_guarda_recupera_e_some_ao_salvar(self):
        self.entrar(self.ana)
        tela = reverse("prontuarios:anamnese", args=[self.marcos.pk])
        self.client.get(tela)   # cria o roteiro sugerido
        campo = f"tema_{self.tema().pk}"
        url = reverse("prontuarios:anamnese_rascunho", args=[self.marcos.pk])
        self.assertTrue(json.loads(self.client.post(url, {campo: "Queixa em andamento."}).content)["guardado"])
        self.assertContains(self.client.get(tela), "Queixa em andamento.")
        self.client.post(tela, {campo: "Queixa em andamento."})
        self.assertFalse(RascunhoAutomatico.objetos_todos.exists())

    def test_mexer_no_roteiro_nao_leva_o_texto_embora(self):
        self.entrar(self.ana)
        tela = reverse("prontuarios:anamnese", args=[self.marcos.pk])
        self.client.get(tela)
        tema = self.tema()
        self.client.post(tela, {f"tema_{tema.pk}": "Escrito antes de mover.", "acao": f"tema:descer:{tema.pk}"})
        self.assertContains(self.client.get(tela), "Escrito antes de mover.")

    def test_cancelar_edicao_volta_para_a_ficha(self):
        self.entrar(self.ana)
        url = reverse("prontuarios:anamnese_rascunho", args=[self.marcos.pk])
        resposta = self.client.post(url, {"acao": "cancelar"})
        self.assertRedirects(resposta, reverse("pacientes:detalhe", args=[self.marcos.pk]), fetch_redirect_response=False)


class EnvioSemOsCampos(BaseTelasProntuario):
    def test_envio_sem_os_campos_nao_cobre_o_texto_salvo(self):
        with contexto.como(self.ana.pk):
            servicos.confirmar(self.sessao, self.marcos, texto="Registro salvo.")
        self.entrar(self.ana)
        url = reverse("prontuarios:rascunho", args=[self.sessao.pk, self.marcos.pk])
        self.assertFalse(json.loads(self.client.post(url, {}).content)["guardado"])
        self.assertFalse(RascunhoAutomatico.objetos_todos.exists())
