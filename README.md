# llm-archives

### Instructions

Click the "Use this template" button for this repository and choose "Create a new repository". You can give it the same name (llm-archives).

Once it's ready, go to [Groq](https://console.groq.com/keys) and follow the directions to get an API key. You'll need to login (or create an account if you don't have one).

Copy the API key value and then click on the Settings of your GitHub repository and click on "Secrets and variables" on the left side, then choose "Codespaces"

Click the green "New Repository Secret" button and paste your API Key into the "Secret" box, then put GROQ_API_KEY in the Name box above it. Click "Add Secret" and click on the name of the repository to return to the main page.

From there, click the green "Code" button and create a new Codespace in the Codespaces tab.

In the Terminal type the following: pip install requests groq beautifulsoup4 feedparser and hit enter.

Then type: python get_stories.py

You should see a file called maryland_matters_posts.json appear. Let's look at it. It contains some details of recent Maryland Matters stories.

Back in the Terminal, type: python entity_extraction.py and watch the output.

This week's response:

The script seemed to help capture every person that was ided in the original Times story, including the reporter which may or may not be useful information to be able to extract. The places go a bit trickier in terms of matters of importance to cite, especially considering the the whole story seemed to really happen just in D.C. so I wouldn't be able to say like, hey this model will tell you the locations the reporter did the reporting at. I mean like one of the lcoations was legit just space. I would want to steer it to be more conservative and only name places that a reporter did their reporting, which can include places where the source is located. Obviously though this should be open enough to mold around stories where there are potentially multiple reporting being fed into a story. Likewise organizations should be tweaked to capture entities by type I think, by that I mean there should be a single government umbrella listing congress, house of reps and the the comittees referenced in the story. The capture though is great, just means there is space for us to transform the collection into something potentially more useful. That would require feeding this knowledge into the model as a data base for the model to reference and also presenting an example of the output. 

Something like this is similar to what I am doing in both the group and individual project work as indexing work can be beneficial to news orgs in keeping track of say sources the org has relied on in the past for expert voices in reporting. Or as in the case of my news org, El Faro, keeping track of where people have been jailed, by who, for how long and whether or not people have died in state custody. I can also see an application for something like this where my news org is able to pull down court records to id people involved in cases and help create a data base of people go through the judicial system. 
