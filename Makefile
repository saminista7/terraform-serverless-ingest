TF_LOCAL = terraform -chdir=envs/local

.PHONY: unit localstack apply test plan destroy

unit:         ## fast tests, no Docker needed
	pytest -q tests/unit

localstack:   ## start the AWS emulator
	docker run -d --name localstack -p 4566:4566 \
	  -v /var/run/docker.sock:/var/run/docker.sock localstack/localstack:4.0.3

apply:        ## create the whole pipeline in LocalStack
	$(TF_LOCAL) init -input=false
	$(TF_LOCAL) apply -auto-approve -input=false
	$(TF_LOCAL) output -json > outputs.json

test:         ## end to end test against what apply created
	pytest -q tests/integration

plan:         ## should print "No changes"
	$(TF_LOCAL) plan -detailed-exitcode

destroy:
	$(TF_LOCAL) destroy -auto-approve
	docker rm -f localstack
