import argparse
import requests

parser = argparse.ArgumentParser(description='Deploy BPMN to Camunda.')
parser.add_argument('bpmn_file', help='Path to the BPMN file')
parser.add_argument('--name', default='request-for-payment-deployment', help='Deployment name')
args = parser.parse_args()

url = 'http://localhost:8080/engine-rest/deployment/create'

with open(args.bpmn_file, 'rb') as bpmn_file:
    files = {
        'data': (args.bpmn_file.split('/')[-1], bpmn_file, 'text/xml')
    }
    data = {
        'deployment-name': args.name,
        'deploy-changed-only': 'true'
    }

    response = requests.post(url, data=data, files=files)

# Show the result
if response.status_code == 200:
    print('✅ Deployment successful:', response.json()['id'])
else:
    print('❌ Deployment failed:', response.status_code, response.text)