import argparse
import requests
import webbrowser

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
    deployment = response.json()
    print('✅ Deployment successful:', deployment['id'])

    # Fetch the process definition
    def_response = requests.get('http://localhost:8080/engine-rest/process-definition?deploymentId=' + deployment['id'])
    if def_response.status_code == 200 and def_response.json():
        process_def = def_response.json()[0]
        definition_id = process_def['id']
        cockpit_url = f"http://localhost:8080/camunda/app/cockpit/default/#/process-definition/{definition_id}/view"
        print("🌐 Cockpit URL:", cockpit_url)

        # Optional: open it in the browser automatically
        webbrowser.open(cockpit_url)
    else:
        print("⚠️ Could not retrieve process definition.")
else:
    print('❌ Deployment failed:', response.status_code, response.text)