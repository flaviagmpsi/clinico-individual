"""A curadora do Consultor grava no acervo e não atravessa o isolamento (ADR-164).

O par, como na `test_administradora`: o que a marca abre (gravar no acervo) e o que ela **não** abre (o paciente e a
conta de outra pessoa). Uma policy que liberasse tudo passaria no primeiro e cairia no segundo. SQL cru, para testar
a terceira camada sozinha.
"""

from django.db import DatabaseError, connection, transaction
from django.test import TransactionTestCase

from contas.models import Psicologo
from core import contexto, db
from pacientes.models import Paciente
from pacientes.servicos import cadastrar_paciente

SENHA = "hamilton-teste-123"


def como(pessoa, sql: str, params=()):
    """Roda o SQL numa transação com o escopo que o middleware daria a esta conta, e devolve a primeira coluna."""
    with transaction.atomic():
        db.assumir_papel_da_aplicacao()
        db.aplicar_escopo(pessoa.pk, administradora=pessoa.is_superuser, curadora=pessoa.curadora_do_consultor)
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchone()[0]


CRIAR_ASSUNTO = ("INSERT INTO consultor_assunto (codigo, nome, quando_usar, a_quem_perguntar, arquivado) "
                 "VALUES (%s, 'Teste', '', '', false) RETURNING codigo")


class Curadora(TransactionTestCase):
    def setUp(self):
        self.ana = Psicologo.objects.create_user(email="ana.cur@t.com", password=SENHA, nome_completo="Ana",
                                                 crp_regiao="04", crp_numero="9101")
        self.flavia = Psicologo.objects.create_user(email="flavia.cur@t.com", password=SENHA,
                                                    nome_completo="Flávia", crp_regiao="04", crp_numero="9102",
                                                    curadora_do_consultor=True)
        with contexto.como(self.ana.pk):
            cadastrar_paciente(Paciente(nome="Paciente da Ana"))
        with contexto.como(self.flavia.pk):
            cadastrar_paciente(Paciente(nome="Paciente da Flávia"))

    def test_grava_no_acervo(self):
        self.assertEqual(como(self.flavia, CRIAR_ASSUNTO, ["TESTE_CUR"]), "TESTE_CUR")

    def test_psicologa_comum_nao_grava_no_acervo(self):
        with self.assertRaises(DatabaseError):
            como(self.ana, CRIAR_ASSUNTO, ["TESTE_ANA"])

    def test_continua_vendo_so_o_proprio_paciente(self):
        """Se este teste cair, a curadora virou administradora — o que a ADR-164 existe para evitar."""
        self.assertEqual(como(self.flavia, "SELECT count(*) FROM pacientes_paciente"), 1)

    def test_continua_vendo_so_a_propria_conta(self):
        self.assertEqual(como(self.flavia, "SELECT count(*) FROM contas_psicologo"), 1)
