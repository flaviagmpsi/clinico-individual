"""O formulário que o **paciente** preenche pelo link de cadastro (ADR-081).

`Form`, e não `ModelForm`: nada aqui grava paciente. O resultado é um dicionário que fica guardado no convite até o
psicólogo revisar. As validações de formato são as mesmas do cadastro feito pelo psicólogo — o que entra pela porta
pública não pode ser mais frouxo do que o que entra pela de dentro.

Princípio da LGPD que guia a tela: **pedir o mínimo**. Obrigatório é só o que o psicólogo precisa para atender com
segurança — nome, nascimento, um telefone, um contato de emergência — e o **endereço**, que o usuário definiu como
obrigatório (Rodada 49): é o que vai no recibo e no contrato. Raça/cor, gênero e medicamento são dado sensível, e
por isso sempre opcionais.
"""

from django import forms
from django.utils import timezone

from core.enderecos import codigo_postal_de_fora, no_brasil, telefone_de_qualquer_pais
from core.formularios import ENDERECO, Autocompletar, LimpaMascara, Segmentado
from pacientes import convites
from pacientes.models import Paciente, cep_valido, cpf_valido, telefone_valido

_TEXTO = {"class": "form-control"}
_NUM = {"class": "form-control", "inputmode": "numeric"}
_CPF = {**_NUM, "data-mascara": "cpf", "placeholder": "000.000.000-00"}
_TELEFONE = {"class": "form-control", "type": "tel", "data-mascara": "telefone", "placeholder": "(31) 98888-7777"}
_CEP = {**_NUM, "data-mascara": "cep", "data-busca-cep": "1", "placeholder": "00000-000"}
_SELECT = {"class": "form-select"}
_CHECK = {"class": "form-check-input"}

_VAZIO = [("", "Selecione")]


def _texto(rotulo, *, obrigatorio=False, tamanho=255, dica="", ajuda="", **atributos):
    return forms.CharField(label=rotulo, required=obrigatorio, max_length=tamanho, help_text=ajuda,
                           widget=forms.TextInput(attrs={**_TEXTO, "placeholder": dica, **atributos}))


def _cpf(rotulo="CPF"):
    return forms.CharField(label=rotulo, required=False, max_length=14, validators=[cpf_valido],
                           widget=forms.TextInput(attrs=_CPF))


def _telefone(rotulo="Telefone", *, obrigatorio=False):
    # Sem validador no campo: o formato do telefone depende do país, e é conferido no `clean()` (ADR-082).
    return forms.CharField(label=rotulo, required=obrigatorio, max_length=20, widget=forms.TextInput(attrs=_TELEFONE))


TELEFONES = ("telefone", "resp_telefone", "emergencia1_telefone", "emergencia2_telefone")


class CadastroPeloPacienteForm(Autocompletar, LimpaMascara, forms.Form):
    # Aqui quem preenche é o próprio paciente, no celular dele: o navegador pode oferecer os dados dele. Os do
    # responsável, de quem paga e dos contatos de emergência ficam desligados (são de outra pessoa).
    AUTOCOMPLETAR = {"nome": "name", "email": "email", "telefone": "tel", "data_nascimento": "bday",
                     "pais": "country-name", **ENDERECO}
    CAMPOS_NUMERICOS = ("cpf", "telefone", "cep", "resp_cpf", "resp_telefone", "pagador_cpf",
                        "emergencia1_telefone", "emergencia2_telefone")

    def campos_numericos(self):
        # O código postal de fora do Brasil pode ter letra: não se tira nada dele (ADR-082).
        return tuple(c for c in self.CAMPOS_NUMERICOS if c != "cep" or self._mora_no_brasil())

    # --- Sobre você ---
    menor = forms.BooleanField(label="Este cadastro é de criança ou adolescente", required=False,
                               widget=forms.CheckboxInput(attrs=_CHECK),
                               help_text="Quem preenche é o responsável. Abre os campos de quem responde pela criança.")
    nome = _texto("Nome completo", obrigatorio=True, autofocus=True)
    nome_social = _texto("Nome social",
                         ajuda="Opcional. Nome que você prefere usar, se for diferente do nome completo.")
    documento_tipo = forms.ChoiceField(
        label="Documento de identificação", required=False, initial="CPF",
        choices=[("CPF", "Tenho CPF"), ("ESTRANGEIRO", "Não tenho CPF (passaporte ou RNM)")],
        widget=Segmentado())
    cpf = _cpf()
    documento_estrangeiro = _texto("Passaporte ou RNM", tamanho=40)
    data_nascimento = forms.DateField(label="Data de nascimento",
                                      widget=forms.DateInput(attrs={**_TEXTO, "type": "date"}, format="%Y-%m-%d"))
    estado_civil = forms.ChoiceField(label="Estado civil", required=False,
                                     choices=_VAZIO + list(Paciente.EstadoCivil.choices),
                                     widget=forms.Select(attrs=_SELECT))

    # --- Contato ---
    telefone = _telefone("Seu telefone")
    email = forms.EmailField(label="E-mail", required=False, widget=forms.EmailInput(attrs=_TEXTO))

    # --- Responsável legal (só para criança e adolescente) ---
    resp_nome = _texto("Nome do responsável")
    resp_parentesco = _texto("Parentesco", tamanho=60, dica="mãe, pai, avó, tutor")
    resp_cpf = _cpf("CPF do responsável")
    resp_telefone = _telefone("Telefone do responsável")
    resp_email = forms.EmailField(label="E-mail do responsável", required=False,
                                  widget=forms.EmailInput(attrs=_TEXTO))

    # --- Responsável financeiro (opcional) ---
    pagador_outro = forms.BooleanField(label="Quem paga é outra pessoa", required=False,
                                       widget=forms.CheckboxInput(attrs=_CHECK))
    pagador_nome = _texto("Nome de quem paga")
    pagador_cpf = _cpf("CPF de quem paga")

    # --- Contato de emergência ---
    emergencia1_nome = _texto("Nome", obrigatorio=True)
    emergencia1_parentesco = _texto("Parentesco", tamanho=60, dica="Ex.: mãe, irmão, amiga")
    emergencia1_telefone = _telefone(obrigatorio=True)
    emergencia2_nome = _texto("Nome")
    emergencia2_parentesco = _texto("Parentesco", tamanho=60, dica="Ex.: mãe, irmão, amiga")
    emergencia2_telefone = _telefone()

    # --- Endereço ---
    pais = _texto("País", tamanho=60)
    cep = forms.CharField(label="CEP", required=False, max_length=12, widget=forms.TextInput(attrs=_CEP))
    logradouro = _texto("Endereço (rua, avenida ou estrada)")
    numero = _texto("Número", tamanho=20)
    complemento = _texto("Complemento", tamanho=100, dica="Apto, bloco, referência")
    bairro = _texto("Bairro", tamanho=100)
    cidade = _texto("Cidade", tamanho=100)
    uf = forms.ChoiceField(label="Estado", required=False, choices=_VAZIO + list(Paciente.UF.choices),
                           widget=forms.Select(attrs=_SELECT))
    # Fora do Brasil não há lista: o estado ou a província se escreve à mão (ADR-082).
    estado_exterior = _texto("Estado ou província", tamanho=60)

    # --- Perfil e saúde ---
    profissao = _texto("Profissão", tamanho=120)
    medicamento = forms.CharField(
        label="Medicamento em uso", required=False, max_length=1000,
        help_text="Se não usa nenhum, escreva “Nenhum”.", widget=forms.Textarea(attrs={**_TEXTO, "rows": 2}))

    # --- LGPD ---
    consentimento = forms.BooleanField(
        label="Li o aviso de privacidade e concordo em enviar estes dados", widget=forms.CheckboxInput(attrs=_CHECK),
        error_messages={"required": "Para enviar o cadastro, é preciso concordar com o aviso de privacidade."})

    # Endereço é obrigatório (decisão do usuário, Rodada 49). CEP, bairro e estado só para quem mora no Brasil: o
    # endereço de fora não tem UF nem CEP de oito números, e o cadastro não pode travar por isso.
    ENDERECO_SEMPRE = ("pais", "logradouro", "numero", "cidade")
    ENDERECO_NO_BRASIL = ("cep", "bairro", "uf")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pais"].initial = "Brasil"
        for campo in self.ENDERECO_SEMPRE + (self.ENDERECO_NO_BRASIL if self._mora_no_brasil() else ()):
            self.fields[campo].required = True

    def _mora_no_brasil(self) -> bool:
        return no_brasil(self.data.get(self.add_prefix("pais"), "") if self.is_bound else "")

    def clean_data_nascimento(self):
        nascimento = self.cleaned_data["data_nascimento"]
        if nascimento > timezone.localdate():
            raise forms.ValidationError("A data de nascimento não pode estar no futuro.")
        return nascimento

    def clean(self):
        dados = super().clean()
        nascimento = dados.get("data_nascimento")
        menor = bool(dados.get("menor"))
        if nascimento:
            idade = convites.idade_em(nascimento)
            if menor and idade >= 18:
                self.add_error("menor", "Pela data de nascimento, a pessoa já tem 18 anos ou mais.")
            elif not menor and idade < 18:
                self.add_error("menor", "Pela data de nascimento, é menor de 18 anos: marque esta opção e informe "
                                        "o responsável.")
        if menor:
            # Criança pode não ter telefone; o responsável tem de ter.
            for campo, mensagem in [("resp_nome", "Informe o nome do responsável."),
                                    ("resp_telefone", "Informe o telefone do responsável.")]:
                if not dados.get(campo) and campo not in self.errors:
                    self.add_error(campo, mensagem)
        elif not dados.get("telefone") and "telefone" not in self.errors:
            self.add_error("telefone", "Informe um telefone para contato.")

        if dados.get("documento_tipo") == "ESTRANGEIRO":
            dados["cpf"] = ""
        else:
            dados["documento_estrangeiro"] = ""
        # Formato é coisa do país (ADR-082): no Brasil, DDD + número e CEP de oito números; fora, o que o país usar.
        aqui = self._mora_no_brasil()
        regras = [(campo, telefone_valido if aqui else telefone_de_qualquer_pais) for campo in TELEFONES]
        regras.append(("cep", cep_valido if aqui else codigo_postal_de_fora))
        for campo, validar in regras:
            if dados.get(campo) and campo not in self.errors:
                try:
                    validar(dados[campo])
                except forms.ValidationError as erro:
                    self.add_error(campo, erro)
        if aqui:
            dados["estado_exterior"] = ""
        else:
            dados["uf"] = ""
        if dados.get("pagador_outro") and not dados.get("pagador_nome"):
            self.add_error("pagador_nome", "Informe o nome de quem paga.")
        if dados.get("emergencia2_nome") and not dados.get("emergencia2_telefone"):
            self.add_error("emergencia2_telefone", "Informe o telefone deste contato.")
        return dados

    def respostas(self) -> dict:
        """O que fica guardado no convite: só texto, no formato que o cadastro do psicólogo entende."""
        dados = self.cleaned_data
        respostas = {campo: dados.get(campo) or "" for campo in convites.CAMPOS_DO_PACIENTE}
        respostas["data_nascimento"] = dados["data_nascimento"].isoformat()
        respostas["menor"] = bool(dados.get("menor"))
        respostas["contatos_de_emergencia"] = [
            {"nome": dados[f"emergencia{n}_nome"], "parentesco": dados.get(f"emergencia{n}_parentesco", ""),
             "telefone": dados.get(f"emergencia{n}_telefone", "")}
            for n in (1, 2) if dados.get(f"emergencia{n}_nome")]
        if dados.get("menor"):
            respostas["responsavel"] = {
                "nome": dados.get("resp_nome", ""), "parentesco": dados.get("resp_parentesco", ""),
                "cpf": dados.get("resp_cpf", ""), "telefone": dados.get("resp_telefone", ""),
                "email": dados.get("resp_email", "")}
        if dados.get("pagador_outro"):
            respostas["pagador"] = {"nome": dados.get("pagador_nome", ""), "cpf": dados.get("pagador_cpf", "")}
        respostas["consentimento_em"] = timezone.now().isoformat()
        return respostas
