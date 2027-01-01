// Jenkins CI/CD for the OpenShift (CRC) deployment.
// Runs on Jenkins' built-in node inside the `jenkins` namespace/project:
//   checkout -> login with the pod's ServiceAccount -> pytest in the running
//   API image -> binary image build/rollout in OpenShift -> live smoke verify.
// The heavy lifting lives in scripts/jenkins-ci.sh (same pattern as the
// Tekton and deploy scripts), so local runs and Jenkins runs share one entrypoint.
pipeline {
    agent any

    options {
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10'))
        timeout(time: 30, unit: 'MINUTES')
    }

    // GitHub cannot reach a local CRC Route, so poll the repository for pushes.
    // On a public GitHub repo this is the in-cluster equivalent of a webhook.
    triggers {
        pollSCM('H/5 * * * *')
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Login to OpenShift') {
            steps {
                sh 'sh scripts/jenkins-ci.sh login'
            }
        }

        stage('Python tests') {
            steps {
                sh 'sh scripts/jenkins-ci.sh test'
            }
        }

        stage('Build image') {
            steps {
                sh 'sh scripts/jenkins-ci.sh build'
            }
        }

        stage('Deploy') {
            steps {
                sh 'sh scripts/jenkins-ci.sh deploy'
            }
        }

        stage('Verify') {
            steps {
                sh 'sh scripts/jenkins-ci.sh verify'
            }
        }
    }

    post {
        always {
            sh 'rm -f /tmp/jenkins-ci-kubeconfig || true'
        }
    }
}
