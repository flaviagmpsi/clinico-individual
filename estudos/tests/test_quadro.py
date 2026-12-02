"""O mapa do caso (ADR-152): isolamento, cartões e setas, texto ↔ quadro, auditoria e as telas."""

import io
import json
import zipfile

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.urls import reverse

from core import contexto, db
from core.models import RegistroAuditoria
from estudos import quadro as mapa
from estudos import servicos
from estudos.models import Area, Cartao, NotaDeEstudo, Quadro, Seta
from estudos.tests.test_caderno import Base


class ComQuadro(Base):
    def setUp(self):
        super().setUp()
        with self.como_ana():
            self.quadro = mapa.criar_quadro(self.marcos, "", mapa.MODELO_FORMULACAO)
            self.observo, self.penso = list(self.quadro.areas.order_by("y", "x"))[:2]
        with contexto.como(self.bruno.pk):
            self.quadro_do_bruno = mapa.criar_quadro(self.carla, "", mapa.MODELO_EM_BRANCO)
            self.cartao_do_bruno = mapa.criar_cartao(self.quadro_do_bruno, "Segredo da Carla", "hipotese", 0, 0)

    def cartao(self, texto, tipo="livre", area=None, x=None, y=None):
        area = area or self.observo
        with self.como_ana():
            return mapa.criar_cartao(self.quadro, texto, tipo, area.x + 24 if x is None else x,
                                     area.y + 60 if y is None else y)

    def de_novo(self, objeto):
        with contexto.como(objeto.psicologo_id):
            return type(objeto).objects.get(pk=objeto.pk)


class Quadros(ComQuadro):
    def test_formulacao_tem_quatro_areas_e_o_primeiro_quadro_e_o_principal(self):
        self.assertTrue(self.quadro.principal)
        with self.como_ana():
            self.assertEqual([a.titulo for a in mapa.em_ordem_de_leitura(list(self.quadro.areas.all()))],
                             ["O que observo", "O que penso", "Comigo na sala", "O que fazer"])
            outro = mapa.criar_quadro(self.marcos, "Revisão após 6 meses", mapa.MODELO_EM_BRANCO)
            self.assertEqual(outro.areas.count(), 0)
        self.assertFalse(outro.principal)

    def test_a_area_do_cartao_e_a_que_contem_o_centro_e_muda_ao_mover(self):
        c = self.cartao("Chega antes do horário", "relato")
        self.assertEqual(c.area, self.observo)
        with self.como_ana():
            mapa.mover_cartao(c, self.penso.x + 30, self.penso.y + 80)
            self.assertEqual(self.de_novo(c).area, self.penso)
            mapa.mover_cartao(c, -2000, -2000)
            self.assertIsNone(self.de_novo(c).area)

    def test_arrastar_a_area_leva_os_cartoes_junto(self):
        c = self.cartao("Dentro")
        antes = c.x
        with self.como_ana():
            mapa.mover_area(self.observo, self.observo.x - 1000, self.observo.y)
        c = self.de_novo(c)
        self.assertEqual((c.x, c.area_id), (antes - 1000, self.observo.pk))

    def test_tirar_a_moldura_mantem_os_cartoes(self):
        c = self.cartao("Fica")
        with self.como_ana():
            mapa.remover_area(self.observo)
        c = self.de_novo(c)
        self.assertIsNone(c.area_id)
        self.assertIsNone(c.arquivado_em)

    def test_cartao_vazio_ou_comprido_demais_e_recusado(self):
        with self.como_ana():
            with self.assertRaises(ValidationError):
                mapa.criar_cartao(self.quadro, "   ")
            with self.assertRaises(ValidationError):
                mapa.criar_cartao(self.quadro, "x" * 2001)

    def test_arquivar_tira_das_vistas_e_restaurar_devolve_com_as_setas(self):
        a, b = self.cartao("A"), self.cartao("B", y=self.observo.y + 200)
        with self.como_ana():
            mapa.criar_seta(self.quadro, a, b, "sustenta")
            mapa.arquivar_cartao(a)
            estado = mapa.estado(self.quadro)
            self.assertEqual([c["id"] for c in estado["cartoes"]], [b.pk])
            self.assertEqual(estado["setas"], [])
            mapa.restaurar_cartao(self.de_novo(a))
            self.assertEqual(len(mapa.estado(self.quadro)["setas"]), 1)


class Setas(ComQuadro):
    def test_seta_liga_dois_cartoes_diferentes_do_mesmo_quadro(self):
        a = self.cartao("A")
        with self.como_ana():
            with self.assertRaises(ValidationError):
                mapa.criar_seta(self.quadro, a, a)
            outro = mapa.criar_quadro(self.marcos, "Outro", mapa.MODELO_EM_BRANCO)
            longe = mapa.criar_cartao(outro, "Em outro quadro")
            with self.assertRaises(ValidationError):
                mapa.criar_seta(self.quadro, a, longe)

    def test_rotulos_usados_vem_antes_das_sugestoes(self):
        a, b = self.cartao("A"), self.cartao("B")
        with self.como_ana():
            mapa.criar_seta(self.quadro, a, b, "Repete o pai")
            self.assertEqual(mapa.rotulos_usados(self.quadro)[:2], ["Repete o pai", "sustenta"])


class Auditoria(ComQuadro):
    def registros(self, objeto):
        with self.como_ana():
            return list(RegistroAuditoria.objects.filter(alvo=objeto._meta.label_lower, alvo_id=objeto.pk)
                        .order_by("id").values_list("acao", "campos"))

    def test_mover_nao_suja_a_trilha_e_mudar_o_texto_entra(self):
        c = self.cartao("Primeiro texto")
        with self.como_ana():
            mapa.mover_cartao(c, 900, 900)
            mapa.editar_cartao(c, texto="Texto mudado")
        acoes = self.registros(c)
        self.assertEqual([a for a, _ in acoes], [RegistroAuditoria.Acao.CRIAR, RegistroAuditoria.Acao.ALTERAR])
        self.assertEqual(acoes[1][1], ["texto"])

    def test_a_trilha_fala_do_paciente(self):
        c = self.cartao("X")
        with self.como_ana():
            registro = RegistroAuditoria.objects.filter(alvo="estudos.cartao", alvo_id=c.pk).first()
        self.assertEqual((registro.titular, registro.titular_id), ("pacientes.paciente", self.marcos.pk))


class Isolamento(ComQuadro):
    def test_manager_nao_entrega_o_quadro_de_outro_psicologo(self):
        with self.como_ana():
            self.assertFalse(Quadro.objects.filter(pk=self.quadro_do_bruno.pk).exists())
            self.assertFalse(Cartao.objects.filter(pk=self.cartao_do_bruno.pk).exists())

    def test_seta_nao_liga_a_cartao_de_outro_psicologo(self):
        a = self.cartao("A")
        with self.como_ana(), self.assertRaises(ValidationError):
            Seta(quadro=self.quadro, origem=a, destino=self.cartao_do_bruno).save()

    def test_rls_nao_entrega_nada_do_mapa_de_outro_psicologo_nem_por_sql_cru(self):
        if connection.vendor != "postgresql":
            self.skipTest("RLS exige PostgreSQL.")
        a, b = self.cartao("Da Ana"), self.cartao("Outro da Ana")
        with self.como_ana():
            mapa.criar_seta(self.quadro, a, b)
        with transaction.atomic():
            db.assumir_papel_da_aplicacao()
            db.aplicar_escopo(self.ana.pk)
            with connection.cursor() as cursor:
                cursor.execute("SELECT texto FROM estudos_cartao ORDER BY id")
                self.assertEqual(cursor.fetchall(), [("Da Ana",), ("Outro da Ana",)])
                cursor.execute("SELECT count(*) FROM estudos_quadro")
                self.assertEqual(cursor.fetchone()[0], 1)
                cursor.execute("SELECT count(*) FROM estudos_area")
                self.assertEqual(cursor.fetchone()[0], 4)
                cursor.execute("SELECT count(*) FROM estudos_seta")
                self.assertEqual(cursor.fetchone()[0], 1)

    def test_chamadas_sobre_o_quadro_de_outro_psicologo_dao_404(self):
        self.entrar(self.ana)
        for rota in (reverse("estudos:cartao", args=[self.cartao_do_bruno.pk]),
                     reverse("estudos:cartao_arquivar", args=[self.cartao_do_bruno.pk]),
                     reverse("estudos:cartao_crescer", args=[self.cartao_do_bruno.pk]),
                     reverse("estudos:cartao_novo", args=[self.quadro_do_bruno.pk]),
                     reverse("estudos:transformar", args=[self.quadro_do_bruno.pk])):
            self.assertEqual(self.client.post(rota, "{}", content_type="application/json").status_code, 404, rota)
        for rota in (reverse("estudos:mapa", args=[self.carla.pk]),
                     reverse("estudos:baixar_arquivo", args=[self.quadro_do_bruno.pk, "pdf"])):
            self.assertEqual(self.client.get(rota).status_code, 404, rota)
        self.assertIsNone(self.de_novo(self.cartao_do_bruno).arquivado_em)

    def test_cartao_da_ana_nao_vira_seta_para_cartao_do_bruno_pela_tela(self):
        a = self.cartao("A")
        self.entrar(self.ana)
        resposta = self.client.post(reverse("estudos:seta_nova", args=[self.quadro.pk]),
                                    json.dumps({"origem": a.pk, "destino": self.cartao_do_bruno.pk}),
                                    content_type="application/json")
        self.assertEqual(resposta.status_code, 404)


class TextoEQuadro(ComQuadro):
    def montar(self):
        observo = self.cartao("Chega sempre antes do horário", "relato")
        hipotese = self.cartao("Medo de decepcionar quem tem autoridade", "hipotese", self.penso)
        duvida = self.cartao("Será que repete com o pai?", "supervisao", self.penso, y=self.penso.y + 200)
        with self.como_ana():
            mapa.criar_seta(self.quadro, hipotese, observo, "sustenta")
            mapa.criar_seta(self.quadro, duvida, hipotese, "", Seta.Sentido.AMBOS, duvida=True)
        return observo, hipotese, duvida

    def test_quadro_vira_texto_por_area_na_ordem_de_leitura(self):
        self.montar()
        with self.como_ana():
            texto = mapa.texto_corrido(self.quadro)
        self.assertIn("# O que observo\n\nRelato ou observação: Chega sempre antes do horário", texto)
        self.assertIn("Hipótese: Medo de decepcionar quem tem autoridade\nSustenta → Chega sempre antes do horário", texto)
        self.assertIn("Questão para a supervisão: Será que repete com o pai?\n"
                      "Liga a ↔ Medo de decepcionar quem tem autoridade (dúvida)", texto)
        self.assertLess(texto.index("O que observo"), texto.index("O que penso"))

    def test_ida_e_volta_refaz_o_mesmo_desenho(self):
        self.montar()
        with self.como_ana():
            texto = mapa.texto_corrido(self.quadro)
            novo = mapa.criar_quadro(self.marcos, "Cópia", mapa.MODELO_EM_BRANCO)
            mapa.gravar_texto(novo, texto)
            self.assertEqual(mapa.texto_corrido(novo).replace("# Comigo na sala\n\n", "").replace("# O que fazer\n\n", ""),
                             texto.replace("# Comigo na sala\n\n", "").replace("# O que fazer\n\n", ""))
            setas = list(novo.setas.order_by("id"))
        self.assertEqual([(s.rotulo, s.sentido, s.duvida) for s in setas],
                         [("sustenta", "ida", False), ("", "ambos", True)])

    def test_le_tipo_area_ligacao_e_nao_confunde_travessao_com_seta(self):
        previa = mapa.ler_texto(
            "Solto no começo.\n\n# Hipóteses\n\n**Hipótese:** medo do pai\n\n"
            "Interpretacao: a raiva protege [[medo do pai]]\n\n"
            "Ele chegou atrasado\ne disse — sem jeito — que esqueceu\n\n"
            "Supervisão: como lidar?\nContradiz → algo que não existe")
        self.assertEqual([a.titulo for a in previa.areas], [None, "Hipóteses"])
        tipos = [(c.tipo, c.texto) for c in previa.cartoes]
        self.assertEqual(tipos, [
            ("livre", "Solto no começo."), ("hipotese", "medo do pai"),
            ("interpretacao", "a raiva protege medo do pai"),
            ("livre", "Ele chegou atrasado\ne disse — sem jeito — que esqueceu"),
            ("supervisao", "como lidar?")])
        self.assertEqual(previa.cartoes[2].setas[0].destino, 1)
        self.assertEqual([s.alvo for s in previa.nao_achadas], ["algo que não existe"])

    def test_texto_em_quadro_nao_grava_seta_sem_destino_e_entra_embaixo_do_que_existe(self):
        existente = self.cartao("Já estava aqui")
        with self.como_ana():
            previa = mapa.gravar_texto(self.quadro, "# Nova\n\nA\nLiga a → Já estava aqui\n\nB\nSugere → ninguém")
            novos = list(Cartao.objects.filter(quadro=self.quadro).exclude(pk=existente.pk))
            nova_area = Area.objects.get(quadro=self.quadro, titulo="Nova")
        self.assertEqual(len(previa.cartoes), 2)
        self.assertTrue(all(c.area_id == nova_area.pk for c in novos))
        with self.como_ana():
            self.assertEqual(self.quadro.setas.count(), 1)
            fundo = max(a.y + a.altura for a in self.quadro.areas.exclude(pk=nova_area.pk))
        self.assertGreater(nova_area.y, fundo)

    def test_escrever_na_vista_texto_poe_o_cartao_na_area_e_a_area_cresce(self):
        with self.como_ana():
            for i in range(6):
                mapa.cartao_na_area(self.quadro, self.observo, f"Parágrafo {i} " + "palavra " * 30)
            area = Area.objects.get(pk=self.observo.pk)
            self.assertEqual(area.cartoes.count(), 6)
            embaixo = Area.objects.get(quadro=self.quadro, titulo="Comigo na sala")
            ao_lado = Area.objects.get(pk=self.penso.pk)
        self.assertGreater(area.altura, 420)
        self.assertGreaterEqual(embaixo.y, area.y + area.altura)  # a área de baixo desceu junto
        self.assertEqual(ao_lado.y, self.penso.y)  # a do lado ficou onde estava


class CartaoQueCresce(ComQuadro):
    def test_crescer_cria_a_nota_com_titulo_valido_e_unico(self):
        self.nota("Medo do pai")
        c = self.cartao("Medo do pai: [importante]\nE mais uma linha")
        with self.como_ana():
            nota = mapa.crescer(c)
            self.assertEqual(nota.titulo, "Medo do pai importante")
            self.assertEqual(nota.texto, "Medo do pai: [importante]\nE mais uma linha")
            outro = mapa.crescer(self.cartao("Medo do pai"))
            self.assertEqual(outro.titulo, "Medo do pai (2)")
            self.assertEqual(mapa.crescer(self.de_novo(c)).pk, nota.pk)

    def test_nota_da_gaveta_vai_para_o_quadro_e_e_o_mesmo_cartao(self):
        nota = self.nota("Relação com a mãe", "Texto longo [[Pai]]")
        with self.como_ana():
            self.assertEqual(mapa.gaveta(self.marcos)[0]["cartao"], None)
            c = mapa.colocar_nota(self.quadro, nota, 10, 10)
            self.assertEqual(mapa.colocar_nota(self.quadro, nota, 50, 50).pk, c.pk)
            self.assertEqual(mapa.gaveta(self.marcos)[0]["cartao"], c.pk)

    def test_ligacao_entre_notas_aparece_na_rede(self):
        pai = self.nota("Pai")
        mae = self.nota("Mãe", "Lembra o [[Pai]]")
        with self.como_ana():
            a = mapa.colocar_nota(self.quadro, mae, 0, 0)
            b = mapa.colocar_nota(self.quadro, pai, 300, 0)
            self.assertEqual(mapa.estado(self.quadro)["ligacoes_de_nota"], [{"origem": a.pk, "destino": b.pk}])


class Arquivos(ComQuadro):
    def test_iniciais_trocam_o_nome_dentro_dos_cartoes(self):
        self.cartao("Marcos disse que o marcos de antes era outro; Estudo é sobrenome")
        with self.como_ana():
            folha = mapa.folha_do_texto(self.quadro, self.ana)
            com_nome = mapa.folha_do_texto(self.quadro, self.ana, com_nome=True)
        corpo = folha["blocos"][0][1]
        self.assertNotIn("Marcos", corpo + folha["subtitulo"])
        self.assertNotIn("marcos", corpo)
        self.assertIn("M. E. disse", corpo)
        self.assertIn("Marcos Estudo", com_nome["subtitulo"])

    def test_json_canvas_tem_areas_cartoes_e_setas(self):
        a, b = self.cartao("A", "hipotese"), self.cartao("B")
        with self.como_ana():
            mapa.criar_seta(self.quadro, a, b, "sustenta", Seta.Sentido.NENHUM, duvida=True)
            canvas = json.loads(mapa.json_canvas(self.quadro))
        tipos = sorted(n["type"] for n in canvas["nodes"])
        self.assertEqual(tipos, ["group"] * 4 + ["text"] * 2)
        self.assertEqual(canvas["edges"][0]["label"], "sustenta (dúvida)")
        self.assertEqual(canvas["edges"][0]["toEnd"], "none")
        self.assertIn("**Hipótese**", next(n["text"] for n in canvas["nodes"] if n["id"] == f"cartao-{a.pk}"))

    def test_zip_do_caderno_leva_o_quadro(self):
        nota = self.nota("Mãe", "x")
        with self.como_ana():
            mapa.colocar_nota(self.quadro, nota, 0, 0)
            conteudo, _ = servicos.exportar_zip(self.marcos)
        pasta = zipfile.ZipFile(io.BytesIO(conteudo))
        canvas = [n for n in pasta.namelist() if n.endswith(".canvas")]
        self.assertEqual(len(canvas), 1)
        self.assertIn('"file": "Mãe.md"', pasta.read(canvas[0]).decode("utf-8"))


class Telas(ComQuadro):
    def test_aba_da_ficha_abre_o_mapa(self):
        self.entrar(self.ana)
        resposta = self.client.get(reverse("pacientes:detalhe", args=[self.marcos.pk]))
        self.assertContains(resposta, reverse("estudos:mapa", args=[self.marcos.pk]))

    def test_sem_quadro_convida_a_comecar_e_o_post_cria(self):
        self.entrar(self.ana)
        resposta = self.client.get(reverse("estudos:mapa", args=[self.lia.pk]))
        self.assertContains(resposta, "Comece o mapa do caso")
        self.client.post(reverse("estudos:quadro_novo", args=[self.lia.pk]), {"modelo": "branco"})
        with self.como_ana():
            self.assertEqual(Quadro.objects.get(paciente=self.lia).areas.count(), 0)

    def test_mapa_carrega_o_estado_e_registra_que_foi_visto(self):
        self.cartao("Cartao que aparece")
        self.entrar(self.ana)
        resposta = self.client.get(reverse("estudos:mapa", args=[self.marcos.pk]))
        self.assertContains(resposta, 'id="mc-dados"')
        self.assertContains(resposta, "Cartao que aparece")
        with self.como_ana():
            self.assertTrue(RegistroAuditoria.objects.filter(acao=RegistroAuditoria.Acao.VER, alvo="estudos.quadro",
                                                             alvo_id=self.quadro.pk).exists())

    def test_chamadas_criam_movem_ligam_e_devolvem_o_estado(self):
        self.entrar(self.ana)
        criar = reverse("estudos:cartao_novo", args=[self.quadro.pk])
        r1 = self.client.post(criar, json.dumps({"texto": "A", "tipo": "hipotese", "x": 30, "y": 70}),
                              content_type="application/json").json()
        r2 = self.client.post(criar, json.dumps({"texto": "B", "area": self.penso.pk}),
                              content_type="application/json").json()
        self.assertEqual(next(c for c in r2["estado"]["cartoes"] if c["id"] == r2["id"])["area"], self.penso.pk)
        seta = self.client.post(reverse("estudos:seta_nova", args=[self.quadro.pk]),
                                json.dumps({"origem": r1["id"], "destino": r2["id"], "rotulo": "sustenta"}),
                                content_type="application/json").json()
        self.assertEqual(seta["estado"]["setas"][0]["rotulo"], "sustenta")
        movido = self.client.post(reverse("estudos:cartao", args=[r1["id"]]), json.dumps({"x": 5000, "y": 5000}),
                                  content_type="application/json").json()
        self.assertIsNone(next(c for c in movido["estado"]["cartoes"] if c["id"] == r1["id"])["area"])
        erro = self.client.post(criar, json.dumps({"texto": ""}), content_type="application/json")
        self.assertEqual(erro.status_code, 400)
        self.assertIn("Escreva alguma coisa", erro.json()["erro"])

    def test_sem_sessao_a_chamada_recusa_com_403_e_nao_grava(self):
        # O quadro reconhece o 403 e avisa "Sua sessão terminou" com o botão de entrar de novo.
        resposta = self.client.post(reverse("estudos:cartao_novo", args=[self.quadro.pk]),
                                    json.dumps({"texto": "Não deve entrar"}), content_type="application/json")
        self.assertEqual(resposta.status_code, 403)
        with self.como_ana():
            self.assertFalse(Cartao.objects.filter(texto="Não deve entrar").exists())

    def test_transformar_mostra_previa_e_so_grava_ao_confirmar(self):
        self.entrar(self.ana)
        rota = reverse("estudos:transformar", args=[self.quadro.pk])
        resposta = self.client.post(rota, {"texto": "Hipótese: medo\n\nRelato: chegou cedo"})
        self.assertContains(resposta, "Prévia: 2 cartões")
        with self.como_ana():
            self.assertEqual(Cartao.objects.filter(quadro=self.quadro).count(), 0)
        self.client.post(rota, {"texto": "Hipótese: medo\n\nRelato: chegou cedo", "confirmar": "1"})
        with self.como_ana():
            self.assertEqual(sorted(Cartao.objects.filter(quadro=self.quadro).values_list("tipo", flat=True)),
                             ["hipotese", "relato"])

    def test_baixar_pdf_docx_e_canvas_entra_na_trilha(self):
        self.cartao("Marcos chegou cedo", "relato")
        self.entrar(self.ana)
        for formato, inicio in (("pdf", b"%PDF"), ("docx", b"PK"), ("canvas", b"{")):
            resposta = self.client.get(reverse("estudos:baixar_arquivo", args=[self.quadro.pk, formato]))
            self.assertEqual(resposta.status_code, 200, formato)
            self.assertTrue(resposta.content.startswith(inicio), formato)
            self.assertNotIn("Marcos", resposta["Content-Disposition"])
        with self.como_ana():
            self.assertEqual(RegistroAuditoria.objects.filter(acao=RegistroAuditoria.Acao.EXPORTAR,
                                                              alvo="estudos.quadro").count(), 3)

    def test_crescer_pela_tela_devolve_a_nota(self):
        c = self.cartao("Pensamento que vai crescer")
        self.entrar(self.ana)
        resposta = self.client.post(reverse("estudos:cartao_crescer", args=[c.pk]), "{}",
                                    content_type="application/json").json()
        with self.como_ana():
            self.assertEqual(NotaDeEstudo.objects.get(pk=resposta["nota"]).titulo, "Pensamento que vai crescer")
