"""O acervo do Consultor (ADR-149, ADR-151).

**Exceção consciente ao `TenantOwnedModel`.** O acervo é conteúdo do Polaris — o mesmo Código de Ética para
todas as contas —, não dado de psicólogo. Copiá-lo para cada conta multiplicaria o banco e, pior, deixaria contas
com versões diferentes da mesma norma. Em troca, o RLS destas tabelas é outro: **todo mundo lê, só a curadoria
escreve** (`consultor/migrations/0002`). Nada aqui pode conter dado de paciente ou de psicólogo; se um dia
precisar, o lugar é outra tabela, com dono.

Duas colunas vivem só no banco e não aparecem aqui, de propósito:
- `consultor_trecho.busca` — o índice de texto (`tsvector`), coluna gerada pelo próprio Postgres;
- `consultor_trecho.vetor` — o embedding (`pgvector`), que só existe onde a extensão existe (ADR-151).
O Django não precisa conhecê-las para gravar, e não as conhecer impede que uma gravação as estrague.
"""

from django.conf import settings
from django.db import models

from core.models import TenantOwnedModel, ValidaAoSalvar


class Assunto(models.Model):
    """Uma categoria do acervo, que a curadora cria e edita (ADR-162, fatia 5).

    O código é a chave e não muda: é ele que os documentos guardam (a coluna `area`) e que os arquivos do acervo
    citam (`area: REDE`). "Quando usar" é o que a Decisions API lê para mandar a pergunta a este assunto. Assunto
    não se apaga, se arquiva: os documentos continuam nele, e ele sai do roteamento e da lista de escolha.
    """

    codigo = models.CharField("Código", max_length=20, primary_key=True)
    nome = models.CharField("Nome", max_length=80, unique=True)
    quando_usar = models.CharField(
        "Quando usar", max_length=300,
        help_text="Do que tratam as dúvidas deste assunto. O Consultor lê isto para saber onde procurar.")
    a_quem_perguntar = models.CharField(
        "A quem perguntar", max_length=200, blank=True,
        help_text="Quando o acervo não responde. Vazio: a Orientação Técnica (COF) do CRP.")
    arquivado = models.BooleanField("Arquivado", default=False)

    class Meta:
        verbose_name = "Assunto do acervo"
        verbose_name_plural = "Assuntos do acervo"
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Documento(ValidaAoSalvar):
    """Uma fonte do acervo: uma norma, um artigo de licença aberta, um material do time ou a ficha de um livro."""

    class Tipo(models.TextChoices):
        NORMA = "NORMA", "Norma (lei, resolução, instrução)"
        ARTIGO = "ARTIGO", "Artigo de licença aberta"
        MATERIAL = "MATERIAL", "Material do time"
        FICHA = "FICHA", "Ficha de leitura"

    # Os códigos dos assuntos que vieram com o acervo; os novos a curadora cria na tela (`Assunto`).
    class Area(models.TextChoices):
        ETICA = "ETICA", "Ética e CRP"
        DOCUMENTOS = "DOCUMENTOS", "Documentos e prontuário"
        CONTRATO = "CONTRATO", "Contrato terapêutico"
        TEORIA = "TEORIA", "Teoria e leitura"
        IMPOSTO = "IMPOSTO", "Imposto e burocracia"
        REDE = "REDE", "Rede de saúde (RAPS)"
        MULTIPROFISSIONAL = "MULTIPROFISSIONAL", "Trabalho multiprofissional"
        LGPD = "LGPD", "Proteção de dados"

    class Licenca(models.TextChoices):
        # Lei 9.610, art. 8º, IV: lei, resolução e decisão oficial não têm proteção autoral.
        ATO_OFICIAL = "ATO_OFICIAL", "Ato oficial (sem proteção autoral)"
        CC_BY = "CC_BY", "Creative Commons BY"
        PROPRIO = "PROPRIO", "Escrito pelo time"
        # Livro com direito autoral não entra: entra a ficha que o time escreveu sobre ele (ADR-149).
        SO_FICHA = "SO_FICHA", "Só a ficha (o texto da obra não entra)"

    class Situacao(models.TextChoices):
        RASCUNHO = "RASCUNHO", "Rascunho"
        PUBLICADO = "PUBLICADO", "Publicado"

    titulo = models.CharField("Título", max_length=300)
    citacao = models.CharField(
        "Como citar", max_length=120,
        help_text="Forma curta que abre a citação, como “Res. CFP 06/2019”.")
    tipo = models.CharField("Tipo", max_length=10, choices=Tipo.choices)
    area = models.ForeignKey(Assunto, on_delete=models.PROTECT, db_column="area", related_name="documentos",
                             verbose_name="Assunto")
    autoridade = models.CharField("Quem publicou", max_length=120, help_text="CFP, Receita Federal, time do Polaris…")
    licenca = models.CharField("Licença", max_length=12, choices=Licenca.choices)
    fonte_url = models.URLField("Endereço da fonte", max_length=500, blank=True)
    publicado_na_fonte_em = models.DateField("Data na fonte", null=True, blank=True)

    # Vigência no tempo (consultor.md §4): a versão velha não se apaga, ganha data de fim e o selo de revogada.
    revogado_em = models.DateField("Revogado em", null=True, blank=True)
    revogado_por = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="revoga", verbose_name="Revogado por")
    revisar_ate = models.DateField(
        "Revisar até", null=True, blank=True,
        help_text="Tabela do IR, INSS, calendário: quando vence, o documento volta para a fila de revisão.")
    # Honestidade enquanto espera revisão (ADR-012): o vigia viu mudança na fonte e ainda ninguém conferiu.
    em_revisao = models.BooleanField("Pode estar desatualizado", default=False)
    # O vigia (fatia 4) guarda a impressão digital do conteúdo da página oficial. Mudou → `em_revisao` liga sozinho,
    # e o texto novo só entra quando a curadoria aprova (ADR-149, item 6).
    fonte_impressao = models.CharField("Impressão digital da fonte", max_length=64, blank=True)
    fonte_conferida_em = models.DateTimeField("Fonte conferida em", null=True, blank=True)
    fonte_mudou_em = models.DateTimeField("Fonte mudou em", null=True, blank=True)
    fonte_erro = models.CharField("Erro ao conferir a fonte", max_length=200, blank=True)

    texto = models.TextField("Texto integral", help_text="O texto da fonte, literal. Os trechos são cortados dele.")
    observacao = models.CharField("Observação", max_length=300, blank=True)

    # ADR-162: regra que a curadora ditou no chat. Os conflitos são os trechos de norma que ela contradiz; vão junto
    # da regra em toda resposta que a citar, para a psicóloga ver as duas fontes lado a lado.
    regra_da_curadoria = models.BooleanField("Regra ditada pela curadoria", default=False)
    conflitos = models.JSONField("Normas que esta regra contradiz", default=list, blank=True)

    situacao = models.CharField("Situação", max_length=10, choices=Situacao.choices, default=Situacao.RASCUNHO)
    publicado_em = models.DateTimeField("Publicado no acervo em", null=True, blank=True)
    publicado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="Publicado por")
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Documento do acervo"
        verbose_name_plural = "Documentos do acervo"
        ordering = ["area", "citacao"]
        constraints = [
            models.UniqueConstraint(fields=["citacao"], name="consultor_citacao_unica"),
        ]

    def __str__(self):
        return self.citacao

    @property
    def revogado(self) -> bool:
        return self.revogado_em is not None

    @property
    def publicado(self) -> bool:
        return self.situacao == self.Situacao.PUBLICADO


class Trecho(ValidaAoSalvar):
    """A unidade que a busca devolve e que a resposta cita: um artigo, um parágrafo, uma seção.

    Norma é cortada **por dispositivo** para a citação sair "Res. CFP 06/2019, Art. 9º, §1º" e o cartão de fonte
    mostrar exatamente aquele texto. Ver `consultor/cortes.py`.
    """

    documento = models.ForeignKey(Documento, on_delete=models.CASCADE, related_name="trechos")
    ordem = models.PositiveIntegerField("Ordem")
    rotulo = models.CharField("Dispositivo", max_length=120, help_text="“Art. 9º, §1º”, “Seção 3”…")
    # Capítulo/seção em que o trecho está. Ajuda a busca (o título do capítulo diz do que o artigo trata) e a
    # leitura do cartão de fonte.
    caminho = models.CharField("Onde fica", max_length=300, blank=True)
    # Página do PDF em que o trecho começa (ADR-162): a curadora e a psicóloga conferem no arquivo original.
    pagina = models.PositiveIntegerField("Página", null=True, blank=True)
    texto = models.TextField("Texto")

    class Meta:
        verbose_name = "Trecho do acervo"
        verbose_name_plural = "Trechos do acervo"
        ordering = ["documento", "ordem"]
        constraints = [
            models.UniqueConstraint(fields=["documento", "ordem"], name="consultor_trecho_ordem_unica"),
        ]

    def __str__(self):
        return self.citacao

    @property
    def citacao(self) -> str:
        # A regra ditada no chat tem uma seção só, com o título dela, que já está na citação do documento.
        repete = self.documento.regra_da_curadoria and self.rotulo in self.documento.citacao
        rotulo = "" if repete else self.rotulo
        partes = [self.documento.citacao, rotulo, f"p. {self.pagina}" if self.pagina else ""]
        return ", ".join(filter(None, partes))


class OrientacoesDaCuradoria(models.Model):
    """O jeito de responder que a curadora escreve: tom, foco, como indicar livro (ADR-162, item 5).

    Global como o acervo, com o mesmo RLS (migração 0013). Cada gravação é uma versão nova; a vigente é a mais
    recente, e voltar a uma antiga é gravar o texto dela de novo — o histórico nunca perde nada. As travas do
    Consultor (só o acervo, citar, sem diagnóstico) não moram aqui: ficam no código e valem acima disto.
    """

    texto = models.TextField("Orientações", blank=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="Escrito por")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Orientações da curadoria"
        verbose_name_plural = "Orientações da curadoria (versões)"
        ordering = ["-criado_em", "-id"]

    def __str__(self):
        return f"Versão de {self.criado_em:%d/%m/%Y %H:%M}"

    @classmethod
    def vigente(cls) -> str:
        return (cls.objects.values_list("texto", flat=True).first() or "").strip()


# --- O que a psicóloga pergunta (fatia 2) ------------------------------------------------------------------------
# Daqui para baixo, tudo **tem dono** e RLS de dono (migração 0005): a pergunta é da conta que perguntou, e nenhuma
# outra conta a vê. Não é dado clínico — a pergunta sai daqui já sem nome de paciente (ADR-149, item 3) —, por isso
# não herda `Auditado`; e a psicóloga pode apagar a conversa inteira quando quiser.

class Conversa(TenantOwnedModel):
    """Uma sequência de perguntas sobre o mesmo assunto, que a lista "Suas conversas" mostra."""

    titulo = models.CharField("Título", max_length=120)

    class Meta:
        verbose_name = "Conversa com o Consultor"
        verbose_name_plural = "Conversas com o Consultor"
        ordering = ["-atualizado_em"]

    def __str__(self):
        return self.titulo


class Pergunta(TenantOwnedModel):
    """Uma pergunta e a resposta que ela recebeu, congeladas como saíram.

    As fontes ficam **copiadas** aqui (`fontes`), e não apontadas: se a curadoria corrigir ou revogar a norma
    depois, a resposta antiga continua mostrando o trecho em que se baseou, que é o que a psicóloga leu.
    """

    class Avaliacao(models.IntegerChoices):
        UTIL = 1, "Útil"
        NAO_UTIL = -1, "Não ajudou"

    conversa = models.ForeignKey(Conversa, on_delete=models.CASCADE, related_name="perguntas")
    texto = models.TextField("Pergunta (já sem nomes)")
    nomes_retirados = models.PositiveSmallIntegerField("Nomes tirados antes de enviar", default=0)
    encontrou = models.BooleanField("Encontrou resposta nas fontes", default=False)
    resposta = models.TextField("Resposta", blank=True)
    fontes = models.JSONField("Fontes citadas", default=list, blank=True)
    a_quem_perguntar = models.CharField("A quem perguntar", max_length=200, blank=True)
    aviso = models.CharField("Aviso", max_length=300, blank=True,
                             help_text="Por que a resposta saiu incompleta (IA fora do ar, busca só por palavra…).")
    chamou_a_ia = models.BooleanField("Chamou a IA", default=False)
    # "Existe CAPS em tal cidade?": o quadro do CNES, montado por código (`rede_local.py`) e guardado como saiu.
    rede_local = models.JSONField("O que o CNES diz da cidade", default=dict, blank=True)
    avaliacao = models.SmallIntegerField("Avaliação", choices=Avaliacao.choices, null=True, blank=True)

    class Meta:
        verbose_name = "Pergunta ao Consultor"
        verbose_name_plural = "Perguntas ao Consultor"
        ordering = ["criado_em", "id"]

    def __str__(self):
        return self.texto[:80]


class LeituraDeTrilha(TenantOwnedModel):
    """Quais lições de uma trilha a conta já leu, para ela continuar de onde parou (fatia 3).

    Só isso: não gera aviso nem lembrete (o Consultor é banco de conhecimento, decisão de 2026-12-02). Os títulos das
    lições, e não os números, para uma lição nova inserida no meio não bagunçar o que já foi lido.
    """

    documento = models.ForeignKey(Documento, on_delete=models.CASCADE, related_name="leituras")
    lidas = models.JSONField("Lições lidas", default=list, blank=True)

    class Meta:
        verbose_name = "Leitura de trilha"
        verbose_name_plural = "Leituras de trilha"
        constraints = [
            models.UniqueConstraint(fields=["psicologo", "documento"], name="consultor_uma_leitura_por_trilha"),
        ]

    def __str__(self):
        return f"{self.documento} ({len(self.lidas)} lidas)"


# --- A rede no município (fatia 4): o que o CNES diz que existe em cada cidade -------------------------------------
# Globais como o acervo (dado público, igual para todas as contas), com o mesmo RLS: todos leem, só a curadoria — o
# vigia, rodando como curadoria — escreve (migração 0009). Endereço e telefone **não** são guardados, de propósito:
# mudam, e o Consultor manda a psicóloga procurar o endereço atual (decisão da Flávia, 2026-12-01).

class Municipio(models.Model):
    """Os municípios do IBGE. O CNES usa o código de 6 dígitos (o de 7 sem o dígito verificador)."""

    codigo = models.PositiveIntegerField("Código IBGE (6 dígitos)", primary_key=True)
    nome = models.CharField("Nome", max_length=120)
    uf = models.CharField("UF", max_length=2)
    nome_busca = models.CharField("Nome para busca", max_length=120, db_index=True,
                                  help_text="Minúsculo e sem acento, para achar a cidade escrita na pergunta.")

    class Meta:
        verbose_name = "Município"
        verbose_name_plural = "Municípios"
        ordering = ["uf", "nome"]

    def __str__(self):
        return f"{self.nome} ({self.uf})"


class ServicoDaRede(models.Model):
    """Um serviço da RAPS habilitado no município, numa competência do CNES. Só o tipo — nada de nome ou endereço."""

    class Tipo(models.TextChoices):
        CAPS_I = "CAPS_I", "CAPS I"
        CAPS_II = "CAPS_II", "CAPS II"
        CAPS_III = "CAPS_III", "CAPS III"
        CAPS_AD = "CAPS_AD", "CAPS AD"
        CAPS_AD_III = "CAPS_AD_III", "CAPS AD III"
        CAPS_AD_IV = "CAPS_AD_IV", "CAPS AD IV"
        CAPS_I_INFANTIL = "CAPS_i", "CAPS i"

    competencia = models.CharField("Competência (AAAAMM)", max_length=6, db_index=True)
    municipio = models.ForeignKey(Municipio, on_delete=models.CASCADE, related_name="servicos", db_constraint=False)
    cnes = models.CharField("Código CNES", max_length=7)
    tipo = models.CharField("Tipo", max_length=12, choices=Tipo.choices)

    class Meta:
        verbose_name = "Serviço da rede (CNES)"
        verbose_name_plural = "Serviços da rede (CNES)"
        constraints = [
            models.UniqueConstraint(fields=["competencia", "cnes", "tipo"], name="consultor_servico_unico"),
        ]


class ImportacaoDoCnes(models.Model):
    """Uma competência do CNES sendo importada aos poucos, um estado por vez (a rota do vigia tem pouco tempo)."""

    competencia = models.CharField("Competência (AAAAMM)", max_length=6, unique=True)
    ufs_feitas = models.JSONField("Estados já importados", default=list, blank=True)
    concluida_em = models.DateTimeField("Concluída em", null=True, blank=True)
    erro = models.CharField("Último erro", max_length=300, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Importação do CNES"
        verbose_name_plural = "Importações do CNES"
        ordering = ["-competencia"]

    def __str__(self):
        return f"CNES {self.competencia}"
