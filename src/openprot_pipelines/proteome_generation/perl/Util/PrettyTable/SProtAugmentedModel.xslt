<?xml version="1.0"?>
<xsl:stylesheet xmlns:xsl="http://www.w3.org/1999/XSL/Transform" version="1.0">

<xsl:output method="html" indent="yes"/>

<xsl:template match="/entry">

  <p>
<!--
    <xsl:attribute name = "symbol"> 
      <xsl:value-of select="gene/name"/>
    </xsl:attribute>

    <xsl:attribute name = "geneId">
      <xsl:value-of select="dbReference[attribute::type='GeneId']/@id"/>
    </xsl:attribute>
-->
	<p class='title'><xsl:value-of select="protein/name/text()"/></p>

	<p aligh='right'>
	  <xsl:apply-templates mode='geneInfoChildren' select="accession"/>
    </p>

	<b> Functions : </b><br/>
    <xsl:apply-templates mode='geneInfoChildren' select="comment"/>

	<span class='keyword'>
      <xsl:apply-templates name='kw' select="keyword"/>
	</span>
  </p>
</xsl:template>

<xsl:template mode='geneInfoChildren' match="accession">
  <a class='accession'>
    <xsl:attribute name = "href">
      <xsl:value-of select="concat('http://beta.uniprot.org/uniprot/',text())"/>
    </xsl:attribute>
    <xsl:attribute name = "target">
      <xsl:value-of select="'none'"/>
    </xsl:attribute>
    <xsl:value-of select="text()"/>    
  </a>
  <xsl:text disable-output-escaping="yes">&amp;nbsp;</xsl:text>
</xsl:template>

<xsl:template mode='geneInfoChildren' match="comment">
  <p class='comment'>
    <b><xsl:value-of select="@type"/></b>
    <xsl:value-of mode='geneInfoChildren' select="text/text()"/>
  </p>
</xsl:template>

<xsl:template name='kw' match="keyword">
  <xsl:value-of select="text()"/>
  <xsl:text disable-output-escaping="yes">&amp;nbsp;</xsl:text>
</xsl:template>

<xsl:template match="text()|@*"/>

</xsl:stylesheet> 
