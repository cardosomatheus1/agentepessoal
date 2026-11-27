"""Cria (ou atualiza) o endereço fixo do conector do Claude na AWS (27/11): a Lambda agentepessoal-conector
(infra/vm/hermes/conector/lambda_repasse.py) com URL própria, a função dela (só lê /agentepessoal/agent-url no SSM e
escreve log) e o parâmetro /agentepessoal/conector-url-fixa, que o hermes/conector/subir.sh junta ao segredo e põe no
cofre do Matheus. Idempotente. Não guarda nem imprime segredo nenhum (o segredo do caminho nasce e fica na VM).
Usage, da raiz do repositório:  python3 infra/operador/conector_aws.py"""
import io
import json
import time
import zipfile
from pathlib import Path

import boto3

RAIZ = Path(__file__).resolve().parents[2]
REGIAO = "us-east-1"
CONTA = "964862484412"
NOME = "agentepessoal-conector"
PARAM_TUNEL = "/agentepessoal/agent-url"
PARAM_FIXO = "/agentepessoal/conector-url-fixa"


def pacote() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(RAIZ / "infra/vm/hermes/conector/lambda_repasse.py", "lambda_repasse.py")
    return buf.getvalue()


def papel(iam) -> str:
    confianca = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"},
                                                          "Action": "sts:AssumeRole"}]}
    try:
        arn = iam.get_role(RoleName=NOME)["Role"]["Arn"]
    except iam.exceptions.NoSuchEntityException:
        arn = iam.create_role(RoleName=NOME, AssumeRolePolicyDocument=json.dumps(confianca),
                              Description="Conector do Claude: le o endereco do tunel do portal")["Role"]["Arn"]
        time.sleep(10)  # o papel novo demora a valer para a Lambda
    iam.put_role_policy(RoleName=NOME, PolicyName="ler-tunel-e-log", PolicyDocument=json.dumps({
        "Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Action": "ssm:GetParameter",
             "Resource": f"arn:aws:ssm:{REGIAO}:{CONTA}:parameter{PARAM_TUNEL}"},
            {"Effect": "Allow", "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
             "Resource": f"arn:aws:logs:{REGIAO}:{CONTA}:log-group:/aws/lambda/{NOME}:*"}]}))
    return arn


def main() -> int:
    iam, lam, ssm = boto3.client("iam"), boto3.client("lambda", region_name=REGIAO), boto3.client("ssm", region_name=REGIAO)
    arn = papel(iam)
    codigo = pacote()
    try:
        lam.get_function(FunctionName=NOME)
        lam.update_function_code(FunctionName=NOME, ZipFile=codigo)
        lam.get_waiter("function_updated_v2").wait(FunctionName=NOME)
    except lam.exceptions.ResourceNotFoundException:
        for tentativa in range(6):
            try:
                lam.create_function(FunctionName=NOME, Runtime="python3.12", Role=arn, Handler="lambda_repasse.handler",
                                    Code={"ZipFile": codigo}, Timeout=150, MemorySize=256,
                                    Environment={"Variables": {"PARAMETRO_URL": PARAM_TUNEL, "REGIAO_SSM": REGIAO}},
                                    Description="Endereco fixo do conector do Claude (repassa ao tunel do portal)")
                break
            except lam.exceptions.InvalidParameterValueException:
                time.sleep(10)  # papel ainda não propagado
        lam.get_waiter("function_active_v2").wait(FunctionName=NOME)
    try:
        url = lam.get_function_url_config(FunctionName=NOME)["FunctionUrl"]
    except lam.exceptions.ResourceNotFoundException:
        url = lam.create_function_url_config(FunctionName=NOME, AuthType="NONE")["FunctionUrl"]
    for sid, acao, extra in (("url-publica", "lambda:InvokeFunctionUrl", {"FunctionUrlAuthType": "NONE"}),
                             ("url-publica-invoke", "lambda:InvokeFunction", {"InvokedViaFunctionUrl": True})):
        try:
            lam.add_permission(FunctionName=NOME, StatementId=sid, Action=acao, Principal="*", **extra)
        except lam.exceptions.ResourceConflictException:
            pass
        except Exception as e:  # SDK sem o parâmetro novo: a permissão da URL basta nas contas antigas
            print("aviso:", sid, type(e).__name__)
    ssm.put_parameter(Name=PARAM_FIXO, Value=url.rstrip("/"), Type="String", Overwrite=True)
    print("CONECTOR_AWS_OK", url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
