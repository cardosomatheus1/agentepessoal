import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
c=load('coordenacao_test',ROOT/'helpers/coordenacao.py')
class CoordinationTests(unittest.TestCase):
 def setUp(self):
  self.lead={'id':'test01','nome':'Padaria Teste','handle':'padariateste','etapa':'novo','cidade':'Salvador','segmento':'padaria','nota':83}
 def test_missing_config_never_authorizes(self):
  with patch.dict(os.environ,{'RAIZ_CRM_URL':'','PROSPECTING_BRIDGE_TOKEN':''}):
   with self.assertRaises(c.CoordenacaoIndisponivel):c.permitir(self.lead)
 def test_reserved_lead_never_gets_claimed(self):
  with patch.object(c,'_pedir',return_value={'leads':[{'blocked':True,'leadId':'id'}]}) as request:
   self.assertEqual(c.permitir(self.lead)[0],False);self.assertEqual(request.call_count,1)
 def test_allowed_action_claims_central_ownership(self):
  with patch.object(c,'_pedir',side_effect=[{'leads':[{'blocked':False,'leadId':'lead-id'}]},{'allowed':True}]) as request:
   self.assertEqual(c.permitir(self.lead),(True,''));self.assertEqual(request.call_args.args,('claim',{'leadId':'lead-id'}))
 def test_incomplete_answer_is_closed(self):
  with patch.object(c,'_pedir',return_value={'leads':[]}):self.assertFalse(c.permitir(self.lead)[0])
 def test_optout_and_score_are_preserved(self):
  self.lead.update(etapa='descartado',historico=[{'tipo':'etapa:descartado','texto':'Não quer contato'}])
  row=c.registro(self.lead);self.assertEqual(row['state'],'OPT_OUT');self.assertEqual(row['score'],83)
 def test_preapproved_action_is_not_handed_out_after_partner_reserves(self):
  import tempfile
  from datetime import datetime
  p=load('prospecting_boundary',ROOT/'helpers/prospeccao.py')
  with tempfile.TemporaryDirectory() as tmp:
   p.PASTA=Path(tmp);p.agora=lambda:datetime(2026,11,9,16,tzinfo=p._tz()).timestamp()
   p.definir_conta('teste_boundary','raiz.connect')
   d=p.carregar('teste_boundary');d['config']['exigir_conferencia']=False;d['config']['executar_em_teste']=True
   d['leads']=[{**self.lead,'historico':[],'criado':p.agora()}]
   d['acoes']=[{'id':'test_action','lead_id':self.lead['id'],'tipo':'dm_abertura','estado':'aprovada','decidida':0,'texto':'teste'}]
   p.salvar('teste_boundary',d)
   p._commercial_permit=lambda lead, login="matheus":(False,'reservado por parceiro')
   action,reason=p.proxima('teste_boundary','raiz.connect',repor=False)
   self.assertIsNone(action)
   acao=p.carregar('teste_boundary')['acoes'][0]
   self.assertFalse(acao.get('em_execucao'))
   # 01/12: o bloqueio do ERP é definitivo para essa ação: ela sai da fila (antes travava a fila inteira)
   self.assertEqual(acao['estado'],'cancelada')
 def test_blocked_lead_does_not_jam_the_queue(self):
  # 01/12: o primeiro lead da fila estava reservado no ERP e a rodada parava nele: nada saiu de 17/11 a 01/12
  import tempfile
  from datetime import datetime
  p=load('prospecting_queue',ROOT/'helpers/prospeccao.py')
  with tempfile.TemporaryDirectory() as tmp:
   p.PASTA=Path(tmp);p.agora=lambda:datetime(2026,11,9,16,tzinfo=p._tz()).timestamp()
   p.definir_conta('teste_fila','raiz.connect')
   d=p.carregar('teste_fila');d['config']['exigir_conferencia']=False;d['config']['executar_em_teste']=True
   outro={**self.lead,'id':'test02','handle':'outrapadaria'}
   d['leads']=[{**self.lead,'historico':[],'criado':p.agora()},{**outro,'historico':[],'criado':p.agora()}]
   d['acoes']=[{'id':'a1','lead_id':'test01','tipo':'dm_abertura','estado':'aprovada','decidida':0,'texto':'um'},
               {'id':'a2','lead_id':'test02','tipo':'dm_abertura','estado':'aprovada','decidida':1,'texto':'dois'}]
   p.salvar('teste_fila',d)
   p._commercial_permit=lambda lead, login="matheus":(False,'lead reservado, já cliente ou com pedido de não contato no ERP') if lead['id']=='test01' else (True,'')
   action,reason=p.proxima('teste_fila','raiz.connect',repor=False)
   self.assertEqual(action['id'],'a2')
   acoes={a['id']:a for a in p.carregar('teste_fila')['acoes']}
   self.assertEqual(acoes['a1']['estado'],'cancelada');self.assertIn('ERP',acoes['a1'].get('motivo','') or str(p.eventos('teste_fila',5)))
 def test_erp_down_stops_the_round_and_keeps_the_action(self):
  import tempfile
  from datetime import datetime
  p=load('prospecting_down',ROOT/'helpers/prospeccao.py')
  with tempfile.TemporaryDirectory() as tmp:
   p.PASTA=Path(tmp);p.agora=lambda:datetime(2026,11,9,16,tzinfo=p._tz()).timestamp()
   p.definir_conta('teste_fora','raiz.connect')
   d=p.carregar('teste_fora');d['config']['exigir_conferencia']=False;d['config']['executar_em_teste']=True
   d['leads']=[{**self.lead,'historico':[],'criado':p.agora()}]
   d['acoes']=[{'id':'a1','lead_id':'test01','tipo':'dm_abertura','estado':'aprovada','decidida':0,'texto':'um'}]
   p.salvar('teste_fora',d)
   p._commercial_permit=lambda lead, login="matheus":(False,'não foi possível conferir a reserva no ERP; aguarde')
   action,reason=p.proxima('teste_fora','raiz.connect',repor=False)
   self.assertIsNone(action);self.assertIn('aguarde',reason)
   self.assertEqual(p.carregar('teste_fora')['acoes'][0]['estado'],'aprovada')
 def test_guest_never_inherits_global_raiz_credentials(self):
  with patch.dict(os.environ,{'RAIZ_CRM_URL':'https://api.raizconnect.com.br','PROSPECTING_BRIDGE_TOKEN':'fictitious-global-key-'*3}), patch.object(c,'_cofre_values',return_value={}), patch.object(c,'_pedir') as request:
   for login in ['convidado','teste_convidado']:
    self.assertEqual(c.permitir(self.lead,login=login),(True,''))
    self.assertEqual(c.sincronizar([self.lead],login=login),[])
   request.assert_not_called()
 def test_owner_can_use_per_person_vault_without_restart(self):
  with patch.dict(os.environ,{'RAIZ_CRM_URL':'','PROSPECTING_BRIDGE_TOKEN':''}), patch.object(c,'_cofre_values',return_value={'RAIZ_CRM_URL':'https://api.raizconnect.com.br/','PROSPECTING_BRIDGE_TOKEN':'fictitious-owner-key-'*3}) as vault:
   origin,token=c._configuration('matheus')
   self.assertEqual(origin,'https://api.raizconnect.com.br');self.assertGreaterEqual(len(token),32)
   vault.assert_called_once_with('matheus')
 def test_owner_without_configuration_remains_closed(self):
  with patch.dict(os.environ,{'RAIZ_CRM_URL':'','PROSPECTING_BRIDGE_TOKEN':''}), patch.object(c,'_cofre_values',return_value={}):
   with self.assertRaises(c.CoordenacaoIndisponivel):c.permitir(self.lead,login='matheus')
if __name__=='__main__':unittest.main()
